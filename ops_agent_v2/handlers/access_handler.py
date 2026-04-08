"""
handlers/access_handler.py
--------------------------
门禁权限申请 Handler。

继承：TicketHandler → BaseHandler
内部用 LangGraph 实现 SOP：
  collect_info → (描述不足) ask_user → [END/等下轮]
               → (描述充分) submit_ticket → notify_user → [END]

对外只暴露：
  AccessControlHandler.run(session, user_input) -> str
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from ops_agent_v2.handlers.base_handler import TicketHandler
from ops_agent_v2.intent.intent_model import IntentDefinition
from ops_agent_v2.memory.session_store import append_message, save_session
from ops_agent_v2.tools.llm_client import LLMClientFactory
from ops_agent_v2.tools.ticket_tools import create_access_control_ticket

_MIN_DESC_LEN = 10


# ──────────────────────────────────────────────────────────────────────────────
# LangGraph State
# ──────────────────────────────────────────────────────────────────────────────

class _AccessState(TypedDict):
    session: Dict[str, Any]
    user_input: str
    reply: str
    done: bool


# ──────────────────────────────────────────────────────────────────────────────
# Prompts
# ──────────────────────────────────────────────────────────────────────────────

_SYS_COLLECT = """你是企业内部运维助手，负责处理门禁权限申请。
请引导用户描述清楚遇到的门禁问题，包括：
- 哪个区域/楼层/门禁点无法通过？
- 具体表现是什么？（刷卡无反应、报警、权限不足等）
- 何时开始出现问题？

若描述已经足够清晰（至少描述了问题现象），无需继续追问。
请友好简洁，一次只问一个问题。"""

_SYS_CONFIRM = """你是企业内部运维助手。
用户的门禁问题工单已成功提交。请用简短友好的语气告知：
1. 工单号  2. 已通知门禁系统管理员  3. 请留意飞书消息推送处理结果
语气轻松自然，不超过 3 句话。"""


# ──────────────────────────────────────────────────────────────────────────────
# 图节点
# ──────────────────────────────────────────────────────────────────────────────

def _node_collect(state: _AccessState) -> _AccessState:
    session = state["session"]
    llm = LLMClientFactory.get("worker")

    recent = "\n".join(
        f'{m["role"].upper()}: {m["content"]}' for m in session["messages"][-10:]
    )
    if state["user_input"]:
        recent += f"\nUSER: {state['user_input']}"

    extracted = llm.extract_fields(
        recent,
        {
            "problem_description": (
                "用户描述的门禁问题，包含问题现象、位置等信息，"
                "需要至少一句完整描述（≥10字）"
            ),
        },
    )

    fields: Dict[str, Any] = session.setdefault("collected_fields", {})
    new_desc: Optional[str] = extracted.get("problem_description")
    old_desc: Optional[str] = fields.get("problem_description")
    if new_desc:
        if old_desc and old_desc not in new_desc:
            fields["problem_description"] = f"{old_desc}；{new_desc}"
        else:
            fields["problem_description"] = new_desc
    return state


def _node_ask(state: _AccessState) -> _AccessState:
    session = state["session"]
    fields = session.get("collected_fields", {})
    current_desc = fields.get("problem_description", "")
    llm = LLMClientFactory.get("worker")

    msgs = [{"role": "system", "content": _SYS_COLLECT}]
    for m in session["messages"][-6:]:
        msgs.append({
            "role": "user" if m["role"] == "human" else "assistant",
            "content": m["content"],
        })
    if state["user_input"]:
        msgs.append({"role": "user", "content": state["user_input"]})
    msgs.append({
        "role": "system",
        "content": (
            f"当前问题描述：「{current_desc}」（描述不足，需要更多细节）。"
            if current_desc
            else "尚未收集到任何描述，请引导用户说明门禁问题。"
        ),
    })

    reply = llm.chat(msgs)
    if state["user_input"]:
        append_message(session, "human", state["user_input"])
    append_message(session, "assistant", reply)
    save_session(session)
    return {**state, "reply": reply, "done": False}


def _node_submit(state: _AccessState) -> _AccessState:
    session = state["session"]
    fields = session["collected_fields"]

    result = create_access_control_ticket(
        user_id=session["user_id"],
        user_name=session["user_name"],
        problem_description=fields["problem_description"],
    )
    session["ticket_id"] = result["ticket_id"]

    if state["user_input"]:
        append_message(session, "human", state["user_input"])
    append_message(
        session, "tool", result["message"],
        tool_name="create_access_control_ticket",
        tool_result=f"ticket_id={result['ticket_id']}",
    )
    save_session(session)
    return {**state, "done": False}


def _node_notify(state: _AccessState) -> _AccessState:
    session = state["session"]
    ticket_id = session.get("ticket_id", "未知")
    desc = session["collected_fields"].get("problem_description", "")
    llm = LLMClientFactory.get("worker")

    reply = llm.chat([
        {"role": "system", "content": _SYS_CONFIRM},
        {"role": "user", "content": f"工单号：{ticket_id}，问题描述：{desc}"},
    ])

    append_message(session, "assistant", reply)
    session["status"] = "completed"
    session["intent"] = "access_control"
    save_session(session)
    return {**state, "reply": reply, "done": True}


def _route_collect(state: _AccessState) -> str:
    fields = state["session"].get("collected_fields", {})
    desc = fields.get("problem_description") or ""
    return "submit" if len(desc.strip()) >= _MIN_DESC_LEN else "ask"


def _build_access_graph() -> Any:
    g = StateGraph(_AccessState)
    g.add_node("collect", _node_collect)
    g.add_node("ask", _node_ask)
    g.add_node("submit", _node_submit)
    g.add_node("notify", _node_notify)
    g.set_entry_point("collect")
    g.add_conditional_edges("collect", _route_collect, {"ask": "ask", "submit": "submit"})
    g.add_edge("ask", END)
    g.add_edge("submit", "notify")
    g.add_edge("notify", END)
    return g.compile()


# ──────────────────────────────────────────────────────────────────────────────
# Handler
# ──────────────────────────────────────────────────────────────────────────────

class AccessControlHandler(TicketHandler):
    """
    门禁权限申请 Handler。
    对外接口：run(session, user_input) -> str
    """

    _graph = _build_access_graph()

    def _get_required_fields(self) -> Dict[str, str]:
        return {
            "problem_description": (
                "用户描述的门禁问题，包含问题现象、位置等信息"
            ),
        }

    def _submit_ticket(self, session: Dict[str, Any]) -> Dict[str, Any]:
        fields = session["collected_fields"]
        return create_access_control_ticket(
            user_id=session["user_id"],
            user_name=session["user_name"],
            problem_description=fields["problem_description"],
        )

    def run(self, session: Dict[str, Any], user_input: str) -> str:
        final = self._graph.invoke(
            _AccessState(session=session, user_input=user_input, reply="", done=False)
        )
        return final["reply"]
