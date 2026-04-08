"""
handlers/base_handler.py
------------------------
Handler 抽象基类体系。

继承层级：
  BaseHandler (ABC)
    ├── TicketHandler       收集信息 + 开工单
    ├── KBHandler           知识库问答（RAG）
    ├── HybridHandler       收集+工单+知识库混合（继承 TicketHandler）
    └── EscalationHandler   人工转接

所有具体 Handler 类（如 NasPermissionHandler）继承其中一个，
重写抽象方法 `run()` 即可。

BaseHandler 提供：
  - intent_def: IntentDefinition  意图配置只读属性
  - run(session, user_input)       核心方法，供 Agent 统一调用
  - _worker_llm / _build_history   通用 LLM 调用辅助
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List

from ops_agent_v2.intent.intent_model import IntentDefinition
from ops_agent_v2.memory.session_store import append_message, get_lc_messages, save_session
from ops_agent_v2.tools.llm_client import LLMClientFactory


class BaseHandler(ABC):
    """
    所有意图处理器的抽象基类。

    子类必须实现：
        run(session, user_input) -> str
    """

    def __init__(self, intent_def: IntentDefinition) -> None:
        self._intent_def = intent_def

    @property
    def intent_def(self) -> IntentDefinition:
        return self._intent_def

    @property
    def intent_id(self) -> str:
        return self._intent_def.id

    @abstractmethod
    def run(self, session: Dict[str, Any], user_input: str) -> str:
        """
        处理一轮用户输入，返回 Agent 回复文本。

        Args:
            session:    当前 session dict（可原地修改，调用方负责持久化）
            user_input: 本轮用户输入

        Returns:
            agent 回复文本
        """

    # ── 通用辅助方法 ──────────────────────────────────────────────────────────

    def _worker_llm(self):
        """获取主 LLM 客户端。"""
        return LLMClientFactory.get("worker")

    def _build_history(
        self,
        session: Dict[str, Any],
        system_prompt: str,
        tail: int = 6,
    ) -> List[Dict[str, str]]:
        """
        构建传给 LLM 的消息列表：[system] + 最近 tail 条历史。
        """
        msgs = [{"role": "system", "content": system_prompt}]
        msgs += get_lc_messages(session)[-tail:]
        return msgs

    def _record_and_save(
        self,
        session: Dict[str, Any],
        user_input: str,
        reply: str,
    ) -> None:
        """将本轮 human + assistant 消息写入 session 并持久化。"""
        if user_input:
            append_message(session, "human", user_input)
        append_message(session, "assistant", reply)
        save_session(session)

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} intent={self.intent_id!r}>"


# ──────────────────────────────────────────────────────────────────────────────
# 大类抽象基类（Category-Level ABCs）
# ──────────────────────────────────────────────────────────────────────────────

class TicketHandler(BaseHandler, ABC):
    """
    收集信息 + 开工单类意图的抽象基类。

    规范子类行为：
      - `_get_required_fields()` 声明需要收集哪些字段
      - `_submit_ticket(session)` 在信息完整后提交工单
      - `run()` 提供标准骨架：LangGraph SOP 图调用入口

    子类可以选择：
      A) 重写 `run()` 用自己的 LangGraph 图（如 NasPermissionHandler）
      B) 使用父类提供的通用实现（StubTicketHandler 走此路径）
    """

    @abstractmethod
    def _get_required_fields(self) -> Dict[str, str]:
        """
        声明必须收集的字段。
        返回: {field_name: field_description}，传给 LLM extract_fields。
        """

    @abstractmethod
    def _submit_ticket(self, session: Dict[str, Any]) -> Dict[str, Any]:
        """
        在信息收集完整后提交工单。
        Returns:
            {"ticket_id": str, "message": str, ...}
        """

    def _fields_complete(self, session: Dict[str, Any]) -> bool:
        """检查 collected_fields 是否已满足所有必填字段。"""
        fields = session.get("collected_fields", {})
        return all(fields.get(k) for k in self._get_required_fields())


class KBHandler(BaseHandler, ABC):
    """
    知识库问答类意图的抽象基类（RAG）。
    当前 RAG 功能尚未实现，子类可在此扩展 _query_kb() 方法。
    """

    def _query_kb(self, query: str) -> str:
        """
        查询知识库，返回相关文档摘要。
        TODO: 接入真实 RAG 引擎（如 LlamaIndex / LangChain Retriever）
        """
        return f"[知识库] 暂未配置 RAG 引擎，查询：{query}"


class HybridHandler(TicketHandler, KBHandler, ABC):
    """
    混合类意图：收集+工单+知识库。
    同时继承 TicketHandler 和 KBHandler，拥有两者的能力。
    """


class EscalationHandler(BaseHandler, ABC):
    """
    人工转接类意图的抽象基类。
    子类实现 `_escalate(session)` 完成转接动作。
    """

    @abstractmethod
    def _escalate(self, session: Dict[str, Any]) -> str:
        """执行人工转接，返回告知用户的文本。"""
