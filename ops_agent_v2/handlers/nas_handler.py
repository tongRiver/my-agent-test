"""
handlers/nas_handler.py
-----------------------
网盘权限申请 Handler。

继承：TicketHandler → BaseHandler
内部用 LangGraph 实现 SOP：
  collect_info → (信息不足) ask_user → [END/等下轮]
               → (信息完整) submit_ticket → notify_user → [END]

对外只暴露：
  NasPermissionHandler.run(session, user_input) -> str
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from ops_agent_v2.handlers.base_handler import TicketHandler
from ops_agent_v2.intent.intent_model import IntentDefinition
from ops_agent_v2.memory.session_store import append_message, save_session
from ops_agent_v2.tools.llm_client import LLMClientFactory
from ops_agent_v2.tools.ticket_tools import create_nas_permission_ticket


# ──────────────────────────────────────────────────────────────────────────────
# LangGraph State
# ──────────────────────────────────────────────────────────────────────────────

class _NasState(TypedDict):
    session: Dict[str, Any]
    user_input: str
    reply: str
    done: bool


# ──────────────────────────────────────────────────────────────────────────────
# Prompts
# ──────────────────────────────────────────────────────────────────────────────

_SYS_COLLECT = """你是企业内部运维助手，负责处理网盘权限申请。
需要收集两项必要信息：
1. nas_ip：网盘服务器 IP，如 192.168.1.10
2. nas_directory：目录路径，如 开发部/开发一组

请友好简洁地引导用户提供缺失信息，聚焦当前缺少的字段，不要一次询问太多。
若用户提供信息，先确认再继续。"""

_SYS_CONFIRM = """你是企业内部运维助手。
用户的网盘权限工单已成功提交。请用简短友好的语气告知：
1. 工单号  2. 已通知网盘管理员  3. 请留意飞书消息推送账号密码
语气轻松自然，不超过 3 句话。"""


# ──────────────────────────────────────────────────────────────────────────────
# 图节点（内部私有）
# ──────────────────────────────────────────────────────────────────────────────

def _node_collect(state: _NasState) -> _NasState:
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
            "nas_ip": "网盘服务器 IP 地址，如 192.168.1.10",
            "nas_directory": "目录路径，如 开发部/开发一组",
        },
    )
    fields: Dict[str, Any] = session.setdefault("collected_fields", {})
    for k, v in extracted.items():
        if v:
            fields[k] = v
    return state


def _node_ask(state: _NasState) -> _NasState:
    session = state["session"]
    fields = session.get("collected_fields", {})
    llm = LLMClientFactory.get("worker")

    hints = []
    if fields.get("nas_ip"):
        hints.append(f"已获取 IP：{fields['nas_ip']}")
    else:
        hints.append("尚未获取 IP 地址")
    if fields.get("nas_directory"):
        hints.append(f"已获取目录：{fields['nas_directory']}")
    else:
        hints.append("尚未获取目录路径")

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
        "content": f"当前信息状态：{'; '.join(hints)}。请追问缺失信息。",
    })

    reply = llm.chat(msgs)

    if state["user_input"]:
        append_message(session, "human", state["user_input"])
    append_message(session, "assistant", reply)
    save_session(session)
    return {**state, "reply": reply, "done": False}


def _node_submit(state: _NasState) -> _NasState:
    session = state["session"]
    fields = session["collected_fields"]

    result = create_nas_permission_ticket(
        user_id=session["user_id"],
        user_name=session["user_name"],
        nas_ip=fields["nas_ip"],
        nas_directory=fields["nas_directory"],
    )
    session["ticket_id"] = result["ticket_id"]

    if state["user_input"]:
        append_message(session, "human", state["user_input"])
    append_message(
        session, "tool", result["message"],
        tool_name="create_nas_permission_ticket",
        tool_result=f"ticket_id={result['ticket_id']}",
    )
    save_session(session)
    return {**state, "done": False}


def _node_notify(state: _NasState) -> _NasState:
    session = state["session"]
    ticket_id = session.get("ticket_id", "未知")
    llm = LLMClientFactory.get("worker")

    reply = llm.chat([
        {"role": "system", "content": _SYS_CONFIRM},
        {
            "role": "user",
            "content": (
                f"工单号：{ticket_id}，"
                f"IP={session['collected_fields'].get('nas_ip')}，"
                f"目录={session['collected_fields'].get('nas_directory')}"
            ),
        },
    ])

    append_message(session, "assistant", reply)
    session["status"] = "completed"
    session["intent"] = "nas_permission"
    save_session(session)
    return {**state, "reply": reply, "done": True}


def _route_collect(state: _NasState) -> str:
    fields = state["session"].get("collected_fields", {})
    if fields.get("nas_ip") and fields.get("nas_directory"):
        return "submit"
    return "ask"


def _build_nas_graph() -> Any:
    g = StateGraph(_NasState)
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

class NasPermissionHandler(TicketHandler):
    """
    网盘权限申请 Handler。
    对外接口：run(session, user_input) -> str
    """

    _graph = _build_nas_graph()  # 类级别单例编译

    def _get_required_fields(self) -> Dict[str, str]:
        return {
            "nas_ip": "网盘服务器 IP 地址，如 192.168.1.10",
            "nas_directory": "目录路径，如 开发部/开发一组",
        }

    def _submit_ticket(self, session: Dict[str, Any]) -> Dict[str, Any]:
        fields = session["collected_fields"]
        return create_nas_permission_ticket(
            user_id=session["user_id"],
            user_name=session["user_name"],
            nas_ip=fields["nas_ip"],
            nas_directory=fields["nas_directory"],
        )

    def run(self, session: Dict[str, Any], user_input: str) -> str:
        """执行网盘申请 SOP 一个轮次。"""
        final = self._graph.invoke(
            _NasState(session=session, user_input=user_input, reply="", done=False)
        )
        return final["reply"]
