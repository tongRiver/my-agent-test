"""
memory/session_store.py
-----------------------
多用户 + 多会话记忆管理。

Session JSON 文件路径: data/sessions/{user_id}/{session_id}.json

JSON metadata 字段设计
======================
{
  "session_id":      "uuid4 字符串",
  "user_id":         "用户唯一标识（如工号/邮箱）",
  "user_name":       "用户昵称，供 LLM prompt 使用",
  "intent":          "当前会话意图: null | 'nas_permission' | 'access_control'",
  "status":          "会话状态: 'active' | 'completed' | 'timeout'",
  "created_at":      "ISO8601 时间戳",
  "updated_at":      "ISO8601 时间戳",
  "messages": [
    {
      "role":       "system | human | assistant | tool",
      "content":    "消息文本",
      "timestamp":  "ISO8601 时间戳",
      "tool_name":  "（仅 tool 角色）工具名称",
      "tool_result":"（仅 tool 角色）工具返回摘要"
    }
  ],
  "collected_fields": {
    // 网盘申请: nas_ip, nas_directory
    // 门禁申请: problem_description
  },
  "ticket_id":  "null | 生成的工单 ID"
}
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from ops_agent.config import (
    MAX_HISTORY_MESSAGES,
    SESSION_TIMEOUT_MINUTES,
    SESSIONS_DIR,
)


def _now_iso() -> str:
    return datetime.now().isoformat()


def _session_path(user_id: str, session_id: str) -> str:
    user_dir = os.path.join(SESSIONS_DIR, user_id)
    os.makedirs(user_dir, exist_ok=True)
    return os.path.join(user_dir, f"{session_id}.json")


# ──────────────────────────────────────────────────────────────────────────────
# 核心 CRUD
# ──────────────────────────────────────────────────────────────────────────────

def create_session(user_id: str, user_name: str = "") -> Dict[str, Any]:
    """创建一个新 session 并持久化。"""
    session_id = str(uuid.uuid4())
    data: Dict[str, Any] = {
        "session_id": session_id,
        "user_id": user_id,
        "user_name": user_name or user_id,
        "intent": None,
        "status": "active",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "messages": [],
        "collected_fields": {},
        "ticket_id": None,
    }
    _save(user_id, session_id, data)
    return data


def load_session(user_id: str, session_id: str) -> Optional[Dict[str, Any]]:
    """加载 session，不存在则返回 None。"""
    path = _session_path(user_id, session_id)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_session(session: Dict[str, Any]) -> None:
    """保存 session 到磁盘（自动更新 updated_at）。"""
    session["updated_at"] = _now_iso()
    _save(session["user_id"], session["session_id"], session)


def _save(user_id: str, session_id: str, data: Dict[str, Any]) -> None:
    path = _session_path(user_id, session_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ──────────────────────────────────────────────────────────────────────────────
# 消息操作
# ──────────────────────────────────────────────────────────────────────────────

def append_message(
    session: Dict[str, Any],
    role: str,
    content: str,
    tool_name: Optional[str] = None,
    tool_result: Optional[str] = None,
) -> None:
    """向 session 追加一条消息，超过上限时自动裁剪（保留 system prompt）。"""
    msg: Dict[str, Any] = {
        "role": role,
        "content": content,
        "timestamp": _now_iso(),
    }
    if tool_name:
        msg["tool_name"] = tool_name
    if tool_result:
        msg["tool_result"] = tool_result

    session["messages"].append(msg)

    # 裁剪：保留第一条 system + 最新 N 条
    msgs = session["messages"]
    system_msgs = [m for m in msgs if m["role"] == "system"]
    non_system = [m for m in msgs if m["role"] != "system"]
    if len(non_system) > MAX_HISTORY_MESSAGES:
        non_system = non_system[-MAX_HISTORY_MESSAGES:]
    session["messages"] = system_msgs + non_system


def get_lc_messages(session: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    将 session messages 转换为 LangChain / OpenAI 格式:
    [{"role": "system/user/assistant", "content": "..."}]
    tool 角色消息会被合并进 assistant 的文本里。
    """
    result: List[Dict[str, str]] = []
    for m in session["messages"]:
        role = m["role"]
        content = m["content"]
        if role == "human":
            result.append({"role": "user", "content": content})
        elif role == "assistant":
            result.append({"role": "assistant", "content": content})
        elif role == "tool":
            # 作为 assistant 角色的补充（简化处理）
            result.append({"role": "assistant", "content": f"[工具调用结果] {content}"})
        elif role == "system":
            result.append({"role": "system", "content": content})
    return result


# ──────────────────────────────────────────────────────────────────────────────
# 会话生命周期
# ──────────────────────────────────────────────────────────────────────────────

def is_session_timeout(session: Dict[str, Any]) -> bool:
    updated = datetime.fromisoformat(session["updated_at"])
    return datetime.now() - updated > timedelta(minutes=SESSION_TIMEOUT_MINUTES)


def get_or_create_active_session(
    user_id: str,
    user_name: str = "",
    force_new: bool = False,
) -> Dict[str, Any]:
    """
    查找该用户最新的 active session；
    - 超时或不存在 → 创建新 session
    - force_new=True → 强制创建新 session
    返回 session dict。
    """
    user_dir = os.path.join(SESSIONS_DIR, user_id)
    os.makedirs(user_dir, exist_ok=True)

    if not force_new:
        # 按修改时间倒序找最近的 active session
        files = sorted(
            [f for f in os.listdir(user_dir) if f.endswith(".json")],
            key=lambda f: os.path.getmtime(os.path.join(user_dir, f)),
            reverse=True,
        )
        for fname in files:
            path = os.path.join(user_dir, fname)
            with open(path, "r", encoding="utf-8") as fp:
                s = json.load(fp)
            # 检查该会话的 status 是否为 "active"，并且通过 is_session_timeout(s) 判断它尚未超时。
            if s.get("status") == "active" and not is_session_timeout(s):
                return s

    return create_session(user_id, user_name)


def list_user_sessions(user_id: str) -> List[Dict[str, Any]]:
    """列出某用户的所有 session（摘要信息）。"""
    user_dir = os.path.join(SESSIONS_DIR, user_id)
    if not os.path.exists(user_dir):
        return []
    result = []
    for fname in sorted(os.listdir(user_dir)):
        if not fname.endswith(".json"):
            continue
        path = os.path.join(user_dir, fname)
        with open(path, "r", encoding="utf-8") as f:
            s = json.load(f)
        result.append({
            "session_id": s["session_id"],
            "intent": s["intent"],
            "status": s["status"],
            "created_at": s["created_at"],
            "updated_at": s["updated_at"],
            "ticket_id": s["ticket_id"],
        })
    return result
