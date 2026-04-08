"""
graphs/intent_classifier.py
----------------------------
意图分类器（当前版本：基于关键词的 if-else 实现）。
后续可替换为 LLM 分类器。

支持的意图：
  - "nas_permission"    网盘权限申请
  - "access_control"   门禁权限申请
  - "unknown"          未识别
"""

from __future__ import annotations

# 关键词映射表（后续替换 LLM 时可删除）
_NAS_KEYWORDS = [
    "网盘", "nas", "共享盘", "文件服务器", "目录", "文件夹",
    "开通权限", "网盘权限", "共享文件", "挂载",
]

_ACCESS_KEYWORDS = [
    "门禁", "刷卡", "进不去", "无法进入", "门禁权限",
    "权限申请", "access", "门", "闸机", "刷不了",
]


def classify_intent(user_input: str) -> str:
    """
    基于关键词分类意图。

    Args:
        user_input: 用户输入文本（单条）

    Returns:
        "nas_permission" | "access_control" | "unknown"
    """
    text = user_input.lower()

    nas_score = sum(1 for kw in _NAS_KEYWORDS if kw in text)
    access_score = sum(1 for kw in _ACCESS_KEYWORDS if kw in text)

    if nas_score == 0 and access_score == 0:
        return "unknown"

    if nas_score >= access_score:
        return "nas_permission"
    else:
        return "access_control"


# ── 保留接口供后续 LLM 版本替换 ──────────────────────────────────────────────
def classify_intent_llm(user_input: str, conversation_history: str = "") -> str:
    """
    【预留】使用 LLM 进行意图分类。
    实现时替换此函数体即可，调用方不需要改动。
    """
    # TODO: 调用 LLM 进行意图分类
    raise NotImplementedError("LLM 意图分类器尚未实现，请先使用 classify_intent()")
