"""
agent.py
--------
运维 Agent 主入口。

职责：
1. 多用户 session 管理（通过 session_store）
2. 意图分类（if-else 关键词分类器）
3. 将请求路由到对应的 LangGraph SOP 图执行
4. 处理未识别意图（fallback LLM 对话）

使用方式：
    from ops_agent.agent import OpsAgent
    agent = OpsAgent()

    # 用户发送消息
    reply = agent.chat(user_id="emp001", user_name="张三", message="我要申请网盘权限")
    print(reply)
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ops_agent.graphs.intent_classifier import classify_intent
from ops_agent.graphs.nas_graph import run_nas_flow
from ops_agent.graphs.access_graph import run_access_flow
from ops_agent.memory.session_store import (
    append_message,
    get_or_create_active_session,
    save_session,
)
from ops_agent.tools.llm_client import chat_completion

# ── Fallback 对话 prompt ──────────────────────────────────────────────────────
_FALLBACK_SYSTEM = """你是一个企业内部运维助手（桌面运维 Agent）。
你可以帮助员工处理以下问题：
1. 网盘权限申请：帮助员工申请 NAS/共享盘访问权限
2. 门禁权限申请：帮助员工处理门禁相关问题

如果用户的问题不属于以上范围，请礼貌地说明你当前支持的功能，
并引导用户说明他们的具体需求。
"""

# ── 意图欢迎语 ─────────────────────────────────────────────────────────────────
_INTENT_GREETINGS = {
    "nas_permission": (
        "好的，我来帮您处理网盘权限申请。\n"
        "请问您需要开通哪个 IP 地址的网盘权限？"
        "（如 192.168.1.10）"
    ),
    "access_control": (
        "好的，我来帮您处理门禁权限问题。\n"
        "请描述一下您遇到的具体情况，比如哪里的门禁、出现了什么问题？"
    ),
}


class OpsAgent:
    """
    运维 Agent。
    线程安全：每个用户有独立的 session，不共享状态。
    多用户并发时各自维护独立的 session 对象。
    """

    def __init__(self) -> None:
        # 内存中维护活跃 session 缓存，避免重复磁盘读取
        # key: (user_id, session_id), value: session dict
        self._session_cache: Dict[str, Dict[str, Any]] = {}

    def _get_session(self, user_id: str, user_name: str) -> Dict[str, Any]:
        """获取或创建用户的活跃 session（优先从内存缓存读取）。"""
        # 先尝试从内存缓存获取
        for key, sess in self._session_cache.items():
            uid, _ = key.split("::", 1)
            if uid == user_id and sess.get("status") == "active":
                return sess

        # 缓存未命中，从磁盘加载/创建
        session = get_or_create_active_session(user_id, user_name)
        cache_key = f"{user_id}::{session['session_id']}"
        self._session_cache[cache_key] = session
        return session

    def _invalidate_cache(self, user_id: str) -> None:
        """使某用户的内存缓存失效。"""
        keys_to_del = [k for k in self._session_cache if k.startswith(f"{user_id}::")]
        for k in keys_to_del:
            del self._session_cache[k]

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
            user_id:    用户唯一标识
            message:    用户输入文本
            user_name:  用户姓名（首次使用时设置）
            new_session: 是否强制开启新会话

        Returns:
            agent 回复文本
        """
        if new_session:
            self._invalidate_cache(user_id)

        session = self._get_session(user_id, user_name or user_id)

        # 如果会话已完成，提示开启新会话
        if session.get("status") == "completed":
            self._invalidate_cache(user_id)
            session = get_or_create_active_session(user_id, user_name or user_id, force_new=True)
            cache_key = f"{user_id}::{session['session_id']}"
            self._session_cache[cache_key] = session

        # ── 意图路由 ─────────────────────────────────────────────────────────
        current_intent = session.get("intent")

        if current_intent is None:
            # 首轮：分类意图
            detected = classify_intent(message)

            if detected == "unknown":
                # 无法识别：走 fallback 对话
                return self._fallback_chat(session, message)

            # 识别到意图：设置并发送欢迎回复
            session["intent"] = detected
            greeting = _INTENT_GREETINGS.get(detected, "好的，请告诉我更多信息。")

            # 将用户消息和欢迎语记录到 session
            append_message(session, "human", message)
            append_message(session, "assistant", greeting)
            save_session(session)

            # 更新缓存
            self._session_cache[f"{user_id}::{session['session_id']}"] = session

            return greeting

        # 已知意图：执行对应 SOP
        if current_intent == "nas_permission":
            reply = run_nas_flow(session, message)
        elif current_intent == "access_control":
            reply = run_access_flow(session, message)
        else:
            reply = self._fallback_chat(session, message)

        # 更新缓存中的 session 引用
        self._session_cache[f"{user_id}::{session['session_id']}"] = session

        return reply

    def _fallback_chat(self, session: Dict[str, Any], user_input: str) -> str:
        """意图未识别时的通用对话处理。"""
        from ops_agent.memory.session_store import get_lc_messages

        append_message(session, "human", user_input)

        # 构建对话历史
        history = [{"role": "system", "content": _FALLBACK_SYSTEM}]
        history += get_lc_messages(session)

        reply = chat_completion(history)
        append_message(session, "assistant", reply)
        save_session(session)

        return reply

    def get_session_info(self, user_id: str) -> Optional[Dict[str, Any]]:
        """获取当前用户的 session 摘要（调试用）。"""
        session = self._session_cache.get(
            next(
                (k for k in self._session_cache if k.startswith(f"{user_id}::")),
                None,
            )
        )
        if not session:
            return None
        return {
            "session_id": session["session_id"],
            "intent": session["intent"],
            "status": session["status"],
            "collected_fields": session.get("collected_fields", {}),
            "ticket_id": session.get("ticket_id"),
            "message_count": len(session.get("messages", [])),
        }
