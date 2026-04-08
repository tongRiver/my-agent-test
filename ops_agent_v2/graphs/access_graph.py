"""
graphs/access_graph.py
----------------------
门禁权限申请 SOP — LangGraph 实现。

流程节点：
  start
    ↓
  collect_info   ← 用 LLM 从对话提取 problem_description
    ↓ 信息不完整
  ask_user       ← 向用户追问问题描述（LLM 生成）
    ↑_____________↓ 用户回复
    ↓ 信息完整（描述字数 >= 10 个字）
  submit_ticket  ← 调用工单工具
    ↓
  notify_user    ← 告知用户结果
    ↓
  END
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from ops_agent_v2.memory.session_store import append_message, save_session
from ops_agent_v2.tools.llm_client import chat_completion, extract_fields_via_llm
from ops_agent_v2.tools.ticket_tools import create_access_control_ticket

# ──────────────────────────────────────────────────────────────────────────────
# State 定义
# ──────────────────────────────────────────────────────────────────────────────

class AccessState(TypedDict):
    session: Dict[str, Any]
    user_input: str
    reply: str
    done: bool


# ──────────────────────────────────────────────────────────────────────────────
# Prompt 模板
# ──────────────────────────────────────────────────────────────────────────────

_SYS_COLLECT = """你是一个企业内部运维助手，负责处理门禁权限申请。
你需要引导用户描述清楚遇到的门禁问题，例如：
- 哪个区域/楼层/门禁点无法通过？
- 具体表现是什么？（刷卡无反应、门禁报警、系统提示权限不足等）
- 何时开始出现的问题？

如果用户的描述已经足够清晰（至少描述了问题现象），则不需要继续追问。
请友好、简洁地引导用户提供更多信息，一次只问一个问题。"""

_SYS_CONFIRM = """你是一个企业内部运维助手。
用户已提交了门禁问题工单，工单已成功生成。
请用简短友好的语气告知用户：
1. 工单号
2. 已通知门禁系统管理员
3. 请留意飞书消息推送处理结果
语气轻松自然，不超过 3 句话。"""

# 问题描述最低字数阈值
_MIN_DESC_LENGTH = 10


# ──────────────────────────────────────────────────────────────────────────────
# 节点实现
# ──────────────────────────────────────────────────────────────────────────────

def node_collect_info(state: AccessState) -> AccessState:
    """从当前对话中提取 problem_description。"""
    session = state["session"]

    recent_msgs = session["messages"][-10:]
    conv_text = "\n".join(
        f'{m["role"].upper()}: {m["content"]}' for m in recent_msgs
    )
    if state["user_input"]:
        conv_text += f"\nUSER: {state['user_input']}"

    extracted = extract_fields_via_llm(
        conversation_text=conv_text,
        field_descriptions={
            "problem_description": (
                "用户描述的门禁问题，包含问题现象、位置等信息，"
                "需要至少一句完整的描述（≥10字）"
            ),
        },
    )

    fields: Dict[str, Any] = session.setdefault("collected_fields", {})
    # 累积描述：若新提取到内容，与旧内容合并
    new_desc: Optional[str] = extracted.get("problem_description")
    old_desc: Optional[str] = fields.get("problem_description")
    if new_desc:
        if old_desc and old_desc not in new_desc:
            fields["problem_description"] = f"{old_desc}；{new_desc}"
        else:
            fields["problem_description"] = new_desc

    return state


def node_ask_user(state: AccessState) -> AccessState:
    """生成追问消息，引导用户完善问题描述。"""
    session = state["session"]
    fields: Dict[str, Any] = session.get("collected_fields", {})
    current_desc = fields.get("problem_description", "")

    history_msgs = [
        {"role": "system", "content": _SYS_COLLECT},
    ]
    for m in session["messages"][-6:]:
        role = "user" if m["role"] == "human" else "assistant"
        history_msgs.append({"role": role, "content": m["content"]})

    if state["user_input"]:
        history_msgs.append({"role": "user", "content": state["user_input"]})

    # 状态提示
    status_hint = (
        f"当前收集到的问题描述：「{current_desc}」" if current_desc
        else "目前还没有收集到任何描述，请引导用户说明遇到的门禁问题。"
    )
    history_msgs.append({
        "role": "system",
        "content": status_hint,
    })

    reply = chat_completion(history_msgs)

    if state["user_input"]:
        append_message(session, "human", state["user_input"])
    append_message(session, "assistant", reply)
    save_session(session)

    return {**state, "reply": reply, "done": False}


def node_submit_ticket(state: AccessState) -> AccessState:
    """信息完整，调用工单工具提交。"""
    session = state["session"]
    fields = session.get("collected_fields", {})

    result = create_access_control_ticket(
        user_id=session["user_id"],
        user_name=session["user_name"],
        problem_description=fields["problem_description"],
    )

    session["ticket_id"] = result["ticket_id"]

    if state["user_input"]:
        append_message(session, "human", state["user_input"])
    append_message(
        session,
        "tool",
        result["message"],
        tool_name="create_access_control_ticket",
        tool_result=f"ticket_id={result['ticket_id']}",
    )
    save_session(session)

    return {**state, "done": False}


def node_notify_user(state: AccessState) -> AccessState:
    """生成最终通知消息。"""
    session = state["session"]
    ticket_id = session.get("ticket_id", "未知")
    desc = session["collected_fields"].get("problem_description", "")

    history_msgs = [
        {"role": "system", "content": _SYS_CONFIRM},
        {
            "role": "user",
            "content": f"工单号：{ticket_id}，问题描述：{desc}",
        },
    ]
    reply = chat_completion(history_msgs)

    append_message(session, "assistant", reply)
    session["status"] = "completed"
    session["intent"] = "access_control"
    save_session(session)

    return {**state, "reply": reply, "done": True}


# ──────────────────────────────────────────────────────────────────────────────
# 路由函数
# ──────────────────────────────────────────────────────────────────────────────

def route_after_collect(state: AccessState) -> str:
    """判断问题描述是否足够详细。"""
    fields = state["session"].get("collected_fields", {})
    desc = fields.get("problem_description") or ""
    if len(desc.strip()) >= _MIN_DESC_LENGTH:
        return "submit_ticket"
    return "ask_user"


# ──────────────────────────────────────────────────────────────────────────────
# 构建图
# ──────────────────────────────────────────────────────────────────────────────

def build_access_graph() -> Any:
    g = StateGraph(AccessState)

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
    g.add_edge("ask_user", END)
    g.add_edge("submit_ticket", "notify_user")
    g.add_edge("notify_user", END)

    return g.compile()


access_graph = build_access_graph()


def run_access_flow(session: Dict[str, Any], user_input: str) -> str:
    """
    执行门禁权限申请流程的一个轮次。

    Args:
        session:    当前 session dict（会被原地修改）
        user_input: 用户本轮输入

    Returns:
        agent 回复文本
    """
    init_state: AccessState = {
        "session": session,
        "user_input": user_input,
        "reply": "",
        "done": False,
    }
    final_state = access_graph.invoke(init_state)
    return final_state["reply"]
