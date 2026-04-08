"""
intent/intent_graph.py
----------------------
LLM 驱动的意图识别模块，使用 LangGraph 实现多轮澄清。

设计思路
========
意图识别本身是一个独立的状态机，与业务 SOP 图解耦：

  [START]
     ↓
  [classify]   ← 调用 intent LLM，对当前对话做意图分类
     ↓
     ├── 意图明确（在注册表中找到匹配） → [END]  返回 intent_id
     ├── unknown（LLM 返回 unknown）    → [clarify] ← 向用户追问
     │                                         ↓
     │                               [END]（等待下一轮输入）
     └── needs_clarify（用户问的太笼统） → [clarify] → [END]

State 字段
==========
  messages      : 当前会话中意图识别阶段的消息历史（仅限 intent 阶段）
  user_input    : 本轮用户输入
  intent_id     : 识别结果，None 表示尚未确认
  clarify_reply : 若需要追问，这里存放追问文本
  resolved      : 是否已确认意图

LLM Prompt 设计
===============
classify 节点使用 intent LLM（可与 worker 不同接口），
prompt 中注入 IntentRegistry 生成的意图列表，要求 LLM 只输出意图 id。
clarify 节点使用 intent LLM 生成自然语言追问。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from ops_agent_v2.intent.registry import IntentRegistry
from ops_agent_v2.tools.llm_client import LLMClientFactory


# ──────────────────────────────────────────────────────────────────────────────
# State
# ──────────────────────────────────────────────────────────────────────────────

class IntentState(TypedDict):
    messages: List[Dict[str, str]]   # 意图识别阶段的对话历史（OpenAI 格式）
    user_input: str                   # 本轮用户输入
    intent_id: Optional[str]          # 识别到的意图 id，None = 未确认
    clarify_reply: str                # 追问文本（空字符串 = 无需追问）
    resolved: bool                    # True = 已确认意图，可以路由


# ──────────────────────────────────────────────────────────────────────────────
# Prompt 构造
# ──────────────────────────────────────────────────────────────────────────────

_CLASSIFY_SYSTEM_TMPL = """\
你是一个企业内部运维助手的意图分类器。

{intent_list}

你的任务：
根据用户的对话，判断用户想要办理哪项服务，输出对应的意图 id。

输出规则（严格遵守）：
1. 只输出一个意图 id，不加任何解释、标点或其他文字。
2. 如果用户明确表达了某种需求，输出匹配的意图 id（如 nas_permission）。
3. 如果用户的话语很笼统（如"你好""在吗""有问题"），输出 needs_clarify。
4. 如果用户的需求明确但不属于任何已知意图，输出 unknown。
5. 绝不输出 id 以外的任何内容。

合法输出值（择一）：
{valid_ids}
needs_clarify
unknown
"""

_CLARIFY_SYSTEM = """\
你是一个企业内部运维助手。用户刚刚联系了你，但还没有说明具体需求。

请用简短友好的语言询问用户需要什么帮助。
可以简单介绍你能处理的事项（网盘权限、门禁问题、设备申请等），引导用户说明需求。
不超过 3 句话，语气轻松自然。
"""


def _build_classify_system(registry: IntentRegistry) -> str:
    intent_list = registry.build_intent_list_prompt()
    valid_ids = "\n".join(f"  {iid}" for iid in registry.ids())
    return _CLASSIFY_SYSTEM_TMPL.format(
        intent_list=intent_list,
        valid_ids=valid_ids,
    )


# ──────────────────────────────────────────────────────────────────────────────
# 节点
# ──────────────────────────────────────────────────────────────────────────────

def node_classify(state: IntentState) -> IntentState:
    """
    调用 intent LLM 对当前对话做分类。
    将分类结果写入 state["intent_id"]。
    """
    registry = IntentRegistry.instance()
    intent_llm = LLMClientFactory.get("intent")

    # 构建分类消息列表
    classify_system = _build_classify_system(registry)
    msgs: List[Dict[str, str]] = [{"role": "system", "content": classify_system}]

    # 加入历史 + 本轮输入
    msgs.extend(state["messages"])
    if state["user_input"]:
        msgs.append({"role": "user", "content": state["user_input"]})

    _raw = intent_llm.chat(msgs, temperature=0.0, max_tokens=32)
    raw: str = _raw.strip().lower()

    print(f"INFO {raw}")

    # 去掉可能的引号/空格
    raw = raw.strip('"\'` \n')

    # 验证合法性
    valid = set(registry.ids()) | {"unknown", "needs_clarify"}
    intent_id: Optional[str] = raw if raw in valid else "unknown"

    return {**state, "intent_id": intent_id}


def node_clarify(state: IntentState) -> IntentState:
    """
    意图不明确时，生成追问文本。
    追问文本写入 state["clarify_reply"]，等待用户下一轮输入。
    """
    intent_llm = LLMClientFactory.get("intent")

    msgs: List[Dict[str, str]] = [{"role": "system", "content": _CLARIFY_SYSTEM}]
    msgs.extend(state["messages"])
    if state["user_input"]:
        msgs.append({"role": "user", "content": state["user_input"]})

    reply = intent_llm.chat(msgs, temperature=0.4, max_tokens=200)

    # 将追问追加到消息历史，供下一轮 classify 使用
    new_messages = list(state["messages"])
    if state["user_input"]:
        new_messages.append({"role": "user", "content": state["user_input"]})
    new_messages.append({"role": "assistant", "content": reply})

    return {
        **state,
        "messages": new_messages,
        "clarify_reply": reply,
        "resolved": False,
    }


def node_mark_resolved(state: IntentState) -> IntentState:
    """意图已确认，标记 resolved=True。"""
    return {**state, "resolved": True, "clarify_reply": ""}


# ──────────────────────────────────────────────────────────────────────────────
# 路由
# ──────────────────────────────────────────────────────────────────────────────

def route_after_classify(state: IntentState) -> str:
    intent_id = state.get("intent_id")
    if intent_id in (None, "unknown", "needs_clarify"):
        return "clarify"
    return "mark_resolved"


# ──────────────────────────────────────────────────────────────────────────────
# 图构建
# ──────────────────────────────────────────────────────────────────────────────

def _build_intent_graph() -> Any:
    g = StateGraph(IntentState)

    g.add_node("classify", node_classify)
    g.add_node("clarify", node_clarify)
    g.add_node("mark_resolved", node_mark_resolved)

    g.set_entry_point("classify")

    g.add_conditional_edges(
        "classify",
        route_after_classify,
        {
            "clarify": "clarify",
            "mark_resolved": "mark_resolved",
        },
    )
    g.add_edge("clarify", END)       # 追问后挂起，等待用户下一轮输入
    g.add_edge("mark_resolved", END)

    return g.compile()


# 单例
_intent_graph = _build_intent_graph()


# ──────────────────────────────────────────────────────────────────────────────
# 公开接口
# ──────────────────────────────────────────────────────────────────────────────

class IntentRecognizer:
    """
    意图识别器，封装 LangGraph 调用。
    每个 session 持有一个实例，跨轮次保留 intent-phase 消息历史。

    用法：
        recognizer = IntentRecognizer()
        result = recognizer.recognize(user_input="我要申请网盘")
        # result.resolved == True  → result.intent_id 可用于路由
        # result.resolved == False → result.clarify_reply 发送给用户，等待下一轮
    """

    def __init__(self) -> None:
        # 存储意图识别阶段的对话历史（OpenAI 格式消息列表）
        self._messages: List[Dict[str, str]] = []

    def recognize(self, user_input: str) -> IntentState:
        """
        传入本轮用户输入，执行一次意图识别。

        Returns:
            IntentState 字典，关键字段：
              resolved   : bool  是否已确认意图
              intent_id  : str   意图 id（resolved=True 时有效）
              clarify_reply: str 追问文本（resolved=False 时有效）
        """
        init: IntentState = {
            "messages": list(self._messages),  # 传副本，避免图内修改污染
            "user_input": user_input,
            "intent_id": None,
            "clarify_reply": "",
            "resolved": False,
        }
        result: IntentState = _intent_graph.invoke(init)

        # 同步消息历史（以图最终状态为准）
        self._messages = list(result["messages"])
        # 若本轮用户输入尚未被图追加进去，补充
        if user_input and not any(
            m.get("content") == user_input and m.get("role") == "user"
            for m in self._messages
        ):
            self._messages.append({"role": "user", "content": user_input})

        return result

    def reset(self) -> None:
        """重置意图识别历史（开启新会话时调用）。"""
        self._messages = []
