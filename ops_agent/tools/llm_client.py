"""
tools/llm_client.py
-------------------
统一的 LLM 调用封装。
基于 openai SDK，兼容 OpenAI / Azure / 本地代理。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from openai import OpenAI

from ops_agent.config import LLM_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL

_client: Optional[OpenAI] = None


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
    return _client


def chat_completion(
    messages: List[Dict[str, str]],
    model: str = LLM_MODEL,
    temperature: float = 0.3,
    max_tokens: int = 1024,
    **kwargs: Any,
) -> str:
    """
    发起 chat completion 请求，返回助手回复文本。
    messages 格式: [{"role": "system/user/assistant", "content": "..."}]
    """
    client = get_client()
    resp = client.chat.completions.create(
        model=model,
        messages=messages,  # type: ignore[arg-type]
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs,
    )
    return resp.choices[0].message.content or ""


def extract_fields_via_llm(
    conversation_text: str,
    field_descriptions: Dict[str, str],
) -> Dict[str, Optional[str]]:
    """
    从对话文本中提取指定字段，调用LLM。
    field_descriptions: {"field_name": "字段说明"}
    返回: {"field_name": "提取到的值 或 None"}
    """
    fields_prompt = "\n".join(
        f'- {name}: {desc}' for name, desc in field_descriptions.items()
    )
    system_prompt = (
        "你是一个信息提取助手。从以下对话中提取指定字段。\n"
        "规则：\n"
        "1. 如果对话中明确提到了该字段，提取其值；否则输出 null。\n"
        "2. 只输出 JSON 对象，不要任何其他文字。\n"
        "3. 所有字段名使用英文，值使用原文。\n\n"
        f"需要提取的字段：\n{fields_prompt}"
    )
    user_prompt = f"对话内容：\n{conversation_text}"

    import json as _json

    raw = chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.0,
    )
    # 尝试解析 JSON
    try:
        # 去除可能的 markdown 代码块标记
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("```")[1]
            if cleaned.startswith("json"):
                cleaned = cleaned[4:]
        data = _json.loads(cleaned.strip())
    except Exception:
        # 解析失败则全部置 None
        data = {k: None for k in field_descriptions}
    return {k: data.get(k) or None for k in field_descriptions}
