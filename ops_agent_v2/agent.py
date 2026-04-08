"""
agent.py
--------
运维 Agent 主入口（重构版）。

职责：
1. 多用户 session 管理（通过 session_store）
2. LLM 驱动的意图识别（IntentRecognizer + IntentGraph，支持多轮澄清）
3. 通过 IntentRegistry 动态路由到对应 Handler（开闭原则）
4. 处理未识别意图（fallback LLM 对话）

设计要点：
- 每个 (user_id, session_id) 对应一个 IntentRecognizer 实例，跨轮保留意图识别历史
- IntentRegistry 从 intents.yml 读取配置，动态加载 Handler 类，无需修改本文件即可扩展意图
- 意图识别 LLM 与处理 LLM 独立配置（见 config.py）

使用方式：
    from ops_agent.agent import OpsAgent
    agent = OpsAgent()
    reply = agent.chat(user_id="emp001", user_name="张三", message="我要申请网盘权限")
    print(reply)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ops_agent_v2.intent.intent_graph import IntentRecognizer
from ops_agent_v2.intent.registry import IntentRegistry
from ops_agent_v2.memory.session_store import (
    append_message,
    get_lc_messages,
    get_or_create_active_session,
    save_session,
)
from ops_agent_v2.tools.llm_client import LLMClientFactory


# ── Fallback 对话 system prompt（动态注入意图列表）────────────────────────────

def _build_fallback_system() -> str:
    """构建 fallback 对话的 system prompt，动态注入当前注册的意图列表。"""
    registry = IntentRegistry.instance()
    intent_names = "、".join(
        f"【{d.display_name}】" for d in registry.all()
    )
    return (
        "你是一个企业内部桌面运维助手。\n"
        f"你可以帮助员工处理以下问题：{intent_names}。\n\n"
        "如果用户的问题不属于以上范围，请礼貌地说明你当前支持的功能，"
        "并引导用户说明他们的具体需求。\n"
        "回复保持简洁友好，不超过 4 句话。"
    )


# ── session 中存储意图识别器状态的 key ────────────────────────────────────────
_INTENT_MESSAGES_KEY = "intent_phase_messages"


class OpsAgent:
    """
    运维 Agent（重构版）。

    关键改动：
    - 意图识别改为 LLM 驱动（IntentRecognizer），支持多轮澄清
    - 路由改为 IntentRegistry 动态 Handler 工厂
    - 每个活跃 session 持有一个 IntentRecognizer 实例（内存缓存）

    线程安全：每个用户有独立的 session，不共享状态。
    """

    def __init__(self) -> None:
        # session 缓存：key = "user_id::session_id"，value = session dict
        self._session_cache: Dict[str, Dict[str, Any]] = {}
        # 意图识别器缓存：key = "user_id::session_id"，value = IntentRecognizer
        self._recognizer_cache: Dict[str, IntentRecognizer] = {}

    # ── session 管理 ──────────────────────────────────────────────────────────

    def _cache_key(self, user_id: str, session_id: str) -> str:
        return f"{user_id}::{session_id}"

    def _get_session(self, user_id: str, user_name: str) -> Dict[str, Any]:
        """获取或创建用户的活跃 session（优先内存缓存）。"""
        for key, sess in self._session_cache.items():
            uid, _ = key.split("::", 1)
            if uid == user_id and sess.get("status") == "active":
                return sess
        session = get_or_create_active_session(user_id, user_name)
        ck = self._cache_key(user_id, session["session_id"])
        self._session_cache[ck] = session
        return session

    def _invalidate_cache(self, user_id: str) -> None:
        """使某用户的所有内存缓存失效。"""
        keys_to_del = [k for k in self._session_cache if k.startswith(f"{user_id}::")]
        for k in keys_to_del:
            del self._session_cache[k]
            self._recognizer_cache.pop(k, None)

    def _get_recognizer(self, user_id: str, session_id: str) -> IntentRecognizer:
        """
        获取或创建对应 session 的 IntentRecognizer。
        将意图识别的消息历史（intent_phase_messages）从 session 中恢复，
        保证跨轮多次澄清的上下文连贯。
        """
        ck = self._cache_key(user_id, session_id)
        if ck not in self._recognizer_cache:
            recognizer = IntentRecognizer()
            # 若 session 中已有意图识别历史（如程序重启后），恢复之
            session = self._session_cache.get(ck)
            if session and _INTENT_MESSAGES_KEY in session:
                recognizer._messages = list(session[_INTENT_MESSAGES_KEY])
            self._recognizer_cache[ck] = recognizer
        return self._recognizer_cache[ck]

    # ── 主入口 ────────────────────────────────────────────────────────────────

    def chat(
        self,
        user_id: str,
        message: str,
        user_name: str = "",
        new_session: bool = False,
    ) -> str:
        """
        处理用户消息，返回 agent 回复。

        Args:
            user_id:     用户唯一标识（工号/邮箱）
            message:     用户输入文本
            user_name:   用户姓名（首次使用时设置）
            new_session: 是否强制开启新会话

        Returns:
            agent 回复文本
        """
        if new_session:
            self._invalidate_cache(user_id)

        session = self._get_session(user_id, user_name or user_id)

        # 已完成的 session 自动开启新会话
        if session.get("status") == "completed":
            self._invalidate_cache(user_id)
            from ops_agent.memory.session_store import create_session
            session = create_session(user_id, user_name or user_id)
            ck = self._cache_key(user_id, session["session_id"])
            self._session_cache[ck] = session

        current_intent: Optional[str] = session.get("intent")

        # ── 意图已确认：直接路由到对应 Handler ──────────────────────────────
        if current_intent is not None:
            return self._dispatch(session, message)

        # ── 意图未确认：调用 LLM 意图识别 ────────────────────────────────────
        return self._recognize_and_route(session, message)

    # ── 意图识别阶段 ──────────────────────────────────────────────────────────

    def _recognize_and_route(
        self, session: Dict[str, Any], user_input: str
    ) -> str:
        """
        调用 IntentRecognizer 识别意图。
        - resolved=True  → 确认意图，设置 session.intent，转发给 Handler 处理
        - resolved=False → 返回澄清追问文本，等待用户下一轮
        """
        user_id = session["user_id"]
        session_id = session["session_id"]
        recognizer = self._get_recognizer(user_id, session_id)

        result = recognizer.recognize(user_input)

        # 持久化意图识别阶段的消息历史到 session
        session[_INTENT_MESSAGES_KEY] = list(recognizer._messages)

        if not result["resolved"]:
            # 需要追问：记录本轮消息 + 追问文本，等待下一轮
            clarify_reply: str = result["clarify_reply"]
            append_message(session, "human", user_input)
            append_message(session, "assistant", clarify_reply)
            save_session(session)
            ck = self._cache_key(user_id, session_id)
            self._session_cache[ck] = session
            return clarify_reply

        # 意图已确认
        intent_id: str = result["intent_id"]

        if intent_id == "unknown":
            # 不在注册表中：走 fallback
            return self._fallback_chat(session, user_input)

        # 设置 session 意图
        session["intent"] = intent_id

        # 发送 greeting（从 intents.yml 读取）
        registry = IntentRegistry.instance()
        defn = registry.get(intent_id)
        greeting: str = defn.greeting if defn else "好的，请告诉我更多信息。"

        append_message(session, "human", user_input)
        append_message(session, "assistant", greeting)
        save_session(session)

        ck = self._cache_key(user_id, session_id)
        self._session_cache[ck] = session

        return greeting

    # ── Handler 路由 ──────────────────────────────────────────────────────────

    def _dispatch(self, session: Dict[str, Any], user_input: str) -> str:
        """
        已知 session.intent，通过 IntentRegistry 获取 Handler 并执行。
        如果找不到 Handler，降级到 fallback。
        """
        intent_id: str = session["intent"]
        registry = IntentRegistry.instance()
        handler = registry.get_handler(intent_id)

        if handler is None:
            # 配置缺失 / Handler 未实现，降级 fallback
            return self._fallback_chat(session, user_input)

        reply = handler.run(session, user_input)

        # 同步缓存（handler 内部已 save_session，这里只更新内存引用）
        ck = self._cache_key(session["user_id"], session["session_id"])
        self._session_cache[ck] = session

        return reply

    # ── Fallback 对话 ─────────────────────────────────────────────────────────

    def _fallback_chat(self, session: Dict[str, Any], user_input: str) -> str:
        """意图未识别 / 无 Handler 时的通用 LLM 对话。"""
        append_message(session, "human", user_input)

        history: List[Dict[str, str]] = [
            {"role": "system", "content": _build_fallback_system()}
        ]
        history += get_lc_messages(session)

        llm = LLMClientFactory.get("worker")
        reply = llm.chat(history)

        append_message(session, "assistant", reply)
        save_session(session)

        ck = self._cache_key(session["user_id"], session["session_id"])
        self._session_cache[ck] = session

        return reply

    # ── 调试工具 ──────────────────────────────────────────────────────────────

    def get_session_info(self, user_id: str) -> Optional[Dict[str, Any]]:
        """获取当前用户的 session 摘要（调试用）。"""
        key = next(
            (k for k in self._session_cache if k.startswith(f"{user_id}::")),
            None,
        )
        session = self._session_cache.get(key) if key else None
        if not session:
            return None
        return {
            "session_id": session["session_id"],
            "intent": session.get("intent"),
            "status": session.get("status"),
            "collected_fields": session.get("collected_fields", {}),
            "ticket_id": session.get("ticket_id"),
            "message_count": len(session.get("messages", [])),
            "intent_phase_messages": len(session.get(_INTENT_MESSAGES_KEY, [])),
        }

    def new_session(self, user_id: str, user_name: str = "") -> str:
        """
        主动为用户开启新会话（可供外部调用）。
        返回新 session_id。
        """
        self._invalidate_cache(user_id)
        session = get_or_create_active_session(user_id, user_name or user_id, force_new=True)
        ck = self._cache_key(user_id, session["session_id"])
        self._session_cache[ck] = session
        return session["session_id"]
