"""
handlers/stub_handler.py
------------------------
占位（Stub）Handler 实现集合。

用途：
  在 intents.yml 中已注册、但 SOP 图尚未实现的意图，
  使用对应的 Stub Handler 提供最基础的交互：
    - 收集描述 → 生成通用工单 / 回复文档查询 / 执行转接

开发新 SOP 时，只需创建对应的 xxxHandler 并更新 intents.yml 中的 handler 字段即可，
无需修改其他任何代码。
"""

from __future__ import annotations

from typing import Any, Dict

from ops_agent_v2.handlers.base_handler import (
    EscalationHandler,
    HybridHandler,
    KBHandler,
    TicketHandler,
)
from ops_agent_v2.intent.intent_model import IntentDefinition
from ops_agent_v2.memory.session_store import append_message, save_session
from ops_agent_v2.tools.llm_client import LLMClientFactory
from ops_agent_v2.tools.ticket_tools import create_generic_ticket


# ──────────────────────────────────────────────────────────────────────────────
# StubTicketHandler：通用工单流程（用于 device_request / printer_account 等）
# ──────────────────────────────────────────────────────────────────────────────

class StubTicketHandler(TicketHandler):
    """
    通用工单 Handler 骨架实现。
    收集用户的问题描述（单个 problem_description 字段），生成通用工单。
    """

    _MIN_DESC_LEN = 10

    def _get_required_fields(self) -> Dict[str, str]:
        return {
            "problem_description": (
                f"用户描述的{self._intent_def.display_name}相关问题，"
                "需要至少一句完整的描述（≥10字）"
            )
        }

    def _submit_ticket(self, session: Dict[str, Any]) -> Dict[str, Any]:
        desc = session["collected_fields"]["problem_description"]
        return create_generic_ticket(
            user_id=session["user_id"],
            user_name=session["user_name"],
            ticket_type=self.intent_id,
            display_name=self._intent_def.display_name,
            details={"problem_description": desc},
        )

    def run(self, session: Dict[str, Any], user_input: str) -> str:
        """简单的单字段收集 → 工单提交流程（不使用 LangGraph，直接实现）。"""
        llm = self._worker_llm()
        fields = session.setdefault("collected_fields", {})

        # 尝试提取字段
        if user_input:
            recent = "\n".join(
                f'{m["role"].upper()}: {m["content"]}'
                for m in session["messages"][-6:]
            )
            recent += f"\nUSER: {user_input}"
            extracted = llm.extract_fields(recent, self._get_required_fields())
            for k, v in extracted.items():
                if v:
                    old = fields.get(k, "")
                    fields[k] = f"{old}；{v}".lstrip("；") if old and old not in v else v

        # 判断是否完整
        desc = fields.get("problem_description", "")
        if len(desc.strip()) >= self._MIN_DESC_LEN:
            result = self._submit_ticket(session)
            session["ticket_id"] = result["ticket_id"]

            # LLM 生成通知语
            reply = llm.chat(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "你是企业运维助手。用户已提交工单，请用友好简洁的语气告知：\n"
                            f"1. 工单号\n2. 已通知{self._intent_def.display_name}相关负责人\n"
                            "3. 请留意飞书消息反馈，不超过3句。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"工单号：{result['ticket_id']}，问题：{desc}",
                    },
                ]
            )
            if user_input:
                append_message(session, "human", user_input)
            append_message(
                session, "tool", result["message"],
                tool_name="create_generic_ticket",
                tool_result=f"ticket_id={result['ticket_id']}",
            )
            append_message(session, "assistant", reply)
            session["status"] = "completed"
            session["intent"] = self.intent_id
            save_session(session)
            return reply

        # 信息不足：LLM 追问
        system_prompt = (
            f"你是企业运维助手，正在处理【{self._intent_def.display_name}】工单申请。\n"
            f"请友好地引导用户描述他们遇到的具体问题。"
        )
        history = self._build_history(session, system_prompt)
        if user_input:
            history.append({"role": "user", "content": user_input})
        history.append({
            "role": "system",
            "content": (
                f"当前问题描述：「{desc}」（描述不足，需要更多细节）。"
                "请追问用户提供具体情况，只问一个问题。"
            ),
        })
        reply = llm.chat(history)

        if user_input:
            append_message(session, "human", user_input)
        append_message(session, "assistant", reply)
        save_session(session)
        return reply


# ──────────────────────────────────────────────────────────────────────────────
# StubKBHandler：知识库问答占位
# ──────────────────────────────────────────────────────────────────────────────

class StubKBHandler(KBHandler):
    """
    知识库问答占位实现。
    RAG 接入前提供基础 LLM 对话回复，并告知文档功能待上线。
    """

    def run(self, session: Dict[str, Any], user_input: str) -> str:
        llm = self._worker_llm()
        system_prompt = (
            f"你是企业运维助手，正在处理【{self._intent_def.display_name}】相关咨询。\n"
            "知识库文档检索功能正在建设中，请根据你的通用知识尽量给出参考建议，"
            "并告知用户该功能即将上线。"
        )
        history = self._build_history(session, system_prompt)
        if user_input:
            history.append({"role": "user", "content": user_input})
        reply = llm.chat(history)

        self._record_and_save(session, user_input, reply)
        session["intent"] = self.intent_id
        save_session(session)
        return reply


# ──────────────────────────────────────────────────────────────────────────────
# StubHybridHandler：混合类占位
# ──────────────────────────────────────────────────────────────────────────────

class StubHybridHandler(HybridHandler):
    """混合类占位：先 KB 查询，再提示提交工单。"""

    def _get_required_fields(self) -> Dict[str, str]:
        return {
            "problem_description": (
                f"用户描述的{self._intent_def.display_name}相关问题"
            )
        }

    def _submit_ticket(self, session: Dict[str, Any]) -> Dict[str, Any]:
        desc = session["collected_fields"].get("problem_description", "")
        return create_generic_ticket(
            user_id=session["user_id"],
            user_name=session["user_name"],
            ticket_type=self.intent_id,
            display_name=self._intent_def.display_name,
            details={"problem_description": desc},
        )

    def run(self, session: Dict[str, Any], user_input: str) -> str:
        llm = self._worker_llm()
        kb_snippet = self._query_kb(user_input or self._intent_def.display_name)

        system_prompt = (
            f"你是企业运维助手，正在处理【{self._intent_def.display_name}】问题。\n"
            "你需要：\n"
            "1. 提供知识库参考建议（如有）\n"
            "2. 收集用户问题描述，后续将提交工单给运维团队\n\n"
            f"知识库参考：{kb_snippet}"
        )
        history = self._build_history(session, system_prompt)
        if user_input:
            history.append({"role": "user", "content": user_input})

        # 提取信息
        fields = session.setdefault("collected_fields", {})
        if user_input:
            recent = f"USER: {user_input}"
            extracted = llm.extract_fields(recent, self._get_required_fields())
            for k, v in extracted.items():
                if v:
                    fields[k] = v

        desc = fields.get("problem_description", "")
        # 信息足够 → 提交工单
        if len(desc.strip()) >= 10:
            result = self._submit_ticket(session)
            session["ticket_id"] = result["ticket_id"]
            history.append({
                "role": "system",
                "content": (
                    f"问题描述已收集完毕。工单 {result['ticket_id']} 已提交给运维团队。"
                    "请告知用户知识库建议和工单提交情况。"
                ),
            })
            reply = llm.chat(history)
            if user_input:
                append_message(session, "human", user_input)
            append_message(
                session, "tool", result["message"],
                tool_name="create_generic_ticket",
                tool_result=f"ticket_id={result['ticket_id']}",
            )
            append_message(session, "assistant", reply)
            session["status"] = "completed"
            session["intent"] = self.intent_id
            save_session(session)
            return reply

        # 信息不足 → 继续对话
        reply = llm.chat(history)
        self._record_and_save(session, user_input, reply)
        return reply


# ──────────────────────────────────────────────────────────────────────────────
# StubEscalationHandler：人工转接占位
# ──────────────────────────────────────────────────────────────────────────────

class StubEscalationHandler(EscalationHandler):
    """人工转接占位实现：模拟通知人工支持团队。"""

    def _escalate(self, session: Dict[str, Any]) -> str:
        user_name = session.get("user_name", "用户")
        print(
            f"\n[人工转接] 用户 {user_name}（{session['user_id']}）"
            " 请求人工支持，已通知运维值班人员。\n"
        )
        return (
            f"好的 {user_name}，已为您呼叫人工运维支持！"
            "运维同事会在 5 分钟内通过飞书联系您，请保持在线。"
        )

    def run(self, session: Dict[str, Any], user_input: str) -> str:
        reply = self._escalate(session)
        if user_input:
            append_message(session, "human", user_input)
        append_message(session, "assistant", reply)
        session["status"] = "completed"
        session["intent"] = self.intent_id
        save_session(session)
        return reply
