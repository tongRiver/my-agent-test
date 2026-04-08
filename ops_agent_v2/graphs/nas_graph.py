"""
graphs/nas_graph.py
-------------------
网盘权限申请 SOP — LangGraph 实现。

流程节点：
  start
    ↓
  collect_info   ← 用 LLM 从对话中提取 nas_ip / nas_directory
    ↓ 信息不完整
  ask_user       ← 向用户追问缺失信息（LLM 生成回复）
    ↑_____________↓ 用户回复
    ↓ 信息完整
  submit_ticket  ← 调用工单工具
    ↓
  notify_user    ← 告知用户结果
    ↓
  END

State 字段（TypedDict）：
  session      : 当前 session dict（含历史消息、collected_fields 等）
  user_input   : 本轮用户输入
  reply        : 本轮 agent 回复（输出给调用方）
  done         : 是否流程已结束
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from ops_agent_v2.memory.session_store import append_message, save_session
from ops_agent_v2.tools.llm_client import chat_completion, extract_fields_via_llm
from ops_agent_v2.tools.ticket_tools import create_nas_permission_ticket

# ──────────────────────────────────────────────────────────────────────────────
# State 定义
# ──────────────────────────────────────────────────────────────────────────────

class NasState(TypedDict):
    session: Dict[str, Any]      # session dict（引用传递，直接修改）
    user_input: str               # 本轮用户输入
    reply: str                    # 本轮 agent 回复
    done: bool                    # 流程是否完成


# ──────────────────────────────────────────────────────────────────────────────
# Prompt 模板
# ──────────────────────────────────────────────────────────────────────────────

_SYS_COLLECT = """你是一个企业内部运维助手，负责处理网盘权限申请。
你需要从用户的对话中提取以下两个必要信息：
1. nas_ip：网盘服务器的 IP 地址，格式如 192.168.1.10 或 192.0.X.X
2. nas_directory：需要开通权限的目录路径，格式如 开发部/开发一组

请友好、简洁地引导用户提供缺失的信息。不要一次询问太多，聚焦在当前缺少的字段。
如果用户提供了信息，先确认再继续。"""

_SYS_CONFIRM = """你是一个企业内部运维助手。
用户已提交了完整的网盘权限申请，工单已成功生成。
请用简短友好的语气告知用户：
1. 工单号
2. 已通知网盘管理员
3. 请留意飞书消息推送账号密码
不要重复任何技术细节，语气轻松自然。"""


# ──────────────────────────────────────────────────────────────────────────────
# 节点实现
# ──────────────────────────────────────────────────────────────────────────────

def node_collect_info(state: NasState) -> NasState:
    """从当前对话中提取 nas_ip 和 nas_directory。"""
    session = state["session"]

    # 构建用于提取的对话文本（最近 10 条）
    recent_msgs = session["messages"][-10:]
    conv_text = "\n".join(
        f'{m["role"].upper()}: {m["content"]}' for m in recent_msgs
    )
    # 加入本轮用户输入
    if state["user_input"]:
        conv_text += f"\nUSER: {state['user_input']}"

    extracted = extract_fields_via_llm(
        conversation_text=conv_text,
        field_descriptions={
            "nas_ip": "网盘服务器 IP 地址，如 192.168.1.10",
            "nas_directory": "目录路径，如 开发部/开发一组",
        },
    )

    # 合并到 session.collected_fields（不覆盖已有值）
    fields: Dict[str, Any] = session.setdefault("collected_fields", {})
    for k, v in extracted.items():
        if v:
            fields[k] = v

    return state


def node_ask_user(state: NasState) -> NasState:
    """生成追问消息，引导用户提供缺失字段。"""
    session = state["session"]
    fields: Dict[str, Any] = session.get("collected_fields", {})

    nas_ip = fields.get("nas_ip")
    nas_dir = fields.get("nas_directory")

    # 构建对话上下文
    history_msgs = [
        {"role": "system", "content": _SYS_COLLECT},
    ]
    for m in session["messages"][-6:]:
        role = "user" if m["role"] == "human" else "assistant"
        history_msgs.append({"role": role, "content": m["content"]})

    # 当前用户输入
    if state["user_input"]:
        history_msgs.append({"role": "user", "content": state["user_input"]})

    # 告诉 LLM 当前已知信息和缺失信息
    status_hint = []
    if nas_ip:
        status_hint.append(f"已获取 IP：{nas_ip}")
    else:
        status_hint.append("尚未获取 IP 地址")
    if nas_dir:
        status_hint.append(f"已获取目录：{nas_dir}")
    else:
        status_hint.append("尚未获取目录路径")

    history_msgs.append({
        "role": "system",
        "content": f"当前信息收集状态：{'; '.join(status_hint)}。请向用户追问缺失的信息。",
    })

    reply = chat_completion(history_msgs)

    # 记录到 session
    if state["user_input"]:
        append_message(session, "human", state["user_input"])
    append_message(session, "assistant", reply)
    save_session(session)

    return {**state, "reply": reply, "done": False}


def node_submit_ticket(state: NasState) -> NasState:
    """信息完整，调用工单工具提交。"""
    session = state["session"]
    fields = session.get("collected_fields", {})

    result = create_nas_permission_ticket(
        user_id=session["user_id"],
        user_name=session["user_name"],
        nas_ip=fields["nas_ip"],
        nas_directory=fields["nas_directory"],
    )

    # 保存 ticket_id
    session["ticket_id"] = result["ticket_id"]

    # 记录工具调用
    if state["user_input"]:
        append_message(session, "human", state["user_input"])
    append_message(
        session,
        "tool",
        result["message"],
        tool_name="create_nas_permission_ticket",
        tool_result=f"ticket_id={result['ticket_id']}",
    )
    save_session(session)

    return {**state, "done": False}


def node_notify_user(state: NasState) -> NasState:
    """生成最终通知消息。"""
    session = state["session"]
    ticket_id = session.get("ticket_id", "未知")

    history_msgs = [
        {"role": "system", "content": _SYS_CONFIRM},
        {
            "role": "user",
            "content": (
                f"工单号：{ticket_id}，"
                f"申请信息：IP={session['collected_fields'].get('nas_ip')}，"
                f"目录={session['collected_fields'].get('nas_directory')}"
            ),
        },
    ]
    reply = chat_completion(history_msgs)

    append_message(session, "assistant", reply)
    session["status"] = "completed"
    session["intent"] = "nas_permission"
    save_session(session)

    return {**state, "reply": reply, "done": True}


# ──────────────────────────────────────────────────────────────────────────────
# 路由函数
# ──────────────────────────────────────────────────────────────────────────────

def route_after_collect(state: NasState) -> str:
    """判断信息是否收集完整。"""
    fields = state["session"].get("collected_fields", {})
    if fields.get("nas_ip") and fields.get("nas_directory"):
        return "submit_ticket"
    return "ask_user"


# ──────────────────────────────────────────────────────────────────────────────
# 构建图
# ──────────────────────────────────────────────────────────────────────────────

def build_nas_graph() -> Any:
    g = StateGraph(NasState)

    g.add_node("collect_info", node_collect_info)
    g.add_node("ask_user", node_ask_user)
    g.add_node("submit_ticket", node_submit_ticket)
    g.add_node("notify_user", node_notify_user)

    g.set_entry_point("collect_info")

    g.add_conditional_edges(
        "collect_info",
        route_after_collect,
        {
            "ask_user": "ask_user",
            "submit_ticket": "submit_ticket",
        },
    )
    g.add_edge("ask_user", END)           # 等待用户下一轮输入
    g.add_edge("submit_ticket", "notify_user")
    g.add_edge("notify_user", END)

    return g.compile()


# 单例编译，避免重复构建
nas_graph = build_nas_graph()


def run_nas_flow(session: Dict[str, Any], user_input: str) -> str:
    """
    执行网盘权限申请流程的一个轮次。

    Args:
        session:    当前 session dict（会被原地修改）
        user_input: 用户本轮输入

    Returns:
        agent 回复文本
    """
    init_state: NasState = {
        "session": session,
        "user_input": user_input,
        "reply": "",
        "done": False,
    }
    final_state = nas_graph.invoke(init_state)
    return final_state["reply"]
