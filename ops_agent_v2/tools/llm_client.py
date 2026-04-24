"""
tools/llm_client.py
-------------------
LLM 调用层。

设计说明：
  - LLMClient：封装单个 OpenAI-compatible 接口实例，支持任意 base_url/model/key。
  - LLMClientFactory：工厂单例，管理 worker / intent 两种预置客户端，
    也支持按名称注册自定义客户端，方便后续扩展。
  - 模块级快捷函数 chat_completion() / extract_fields_via_llm() 默认走 worker 客户端，
    保持对旧调用代码的向后兼容。
"""

from __future__ import annotations

import json as _json
from typing import Any, Dict, List, Optional

from openai import OpenAI

from ops_agent_v2.config import (
    INTENT_API_KEY,
    INTENT_BASE_URL,
    INTENT_MODEL,
    WORKER_API_KEY,
    WORKER_BASE_URL,
    WORKER_MODEL,
)
from ops_agent_v2.logger.logger import INFO, DEBUG


# ──────────────────────────────────────────────────────────────────────────────
# LLMClient：单实例封装
# ──────────────────────────────────────────────────────────────────────────────

class LLMClient:
    """
    封装一个 OpenAI-compatible chat completion 端点。
    可通过 LLMClientFactory 按角色获取，也可直接实例化。
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        default_model: str,
        name: str = "unnamed",
    ) -> None:
        self.name = name
        self.default_model = default_model
        self._client = OpenAI(api_key=api_key, base_url=base_url)

    def chat(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
        **kwargs: Any,
    ) -> str:
        """
        发起 chat completion，返回文本回复。
        model 参数为 None 时使用 default_model。
        """
        DEBUG(messages)
        resp = self._client.chat.completions.create(
            model=model or self.default_model,
            messages=messages,  # type: ignore[arg-type]
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )
        res_con = resp.choices[0].message.content
        DEBUG(res_con)
        return res_con or ""

    def extract_fields(
        self,
        conversation_text: str,
        field_descriptions: Dict[str, str],
    ) -> Dict[str, Optional[str]]:
        """
        从对话文本中提取指定字段，返回 {field_name: value_or_None}。
        """
        fields_prompt = "\n".join(
            f"- {name}: {desc}" for name, desc in field_descriptions.items()
        )
        system_prompt = (
            "你是一个信息提取助手。从以下对话中提取指定字段。\n"
            "规则：\n"
            "1. 如果对话中明确提到了该字段，提取其值；否则输出 null。\n"
            "2. 只输出 JSON 对象，不要任何其他文字。\n"
            "3. 所有字段名使用英文，值使用原文。\n\n"
            f"需要提取的字段：\n{fields_prompt}"
        )
        DEBUG("PROMPT: \n{}\n\n{}".format(system_prompt, conversation_text))
        raw = self.chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"对话内容：\n{conversation_text}"},
            ],
            temperature=0.0,
        )
        DEBUG("RAW: \n{}\n".format(raw))
        try:
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("```")[1]
                if cleaned.startswith("json"):
                    cleaned = cleaned[4:]
            data = _json.loads(cleaned.strip())
        except Exception:
            data = {k: None for k in field_descriptions}
        return {k: data.get(k) or None for k in field_descriptions}

    def __repr__(self) -> str:
        return f"<LLMClient name={self.name!r} model={self.default_model!r}>"


# ──────────────────────────────────────────────────────────────────────────────
# LLMClientFactory：管理多套 LLM 客户端
# ──────────────────────────────────────────────────────────────────────────────

class LLMClientFactory:
    """
    工厂单例，管理命名 LLM 客户端。

    内置两个预置角色：
      - "worker"  ：主 LLM，用于对话生成 / 信息提取
      - "intent"  ：意图识别 LLM（可配置不同接口）

    使用示例：
        client = LLMClientFactory.get("worker")
        reply = client.chat([...])

        # 注册自定义客户端（如接入本地模型）
        LLMClientFactory.register("local", LLMClient(...))
    """

    _registry: Dict[str, LLMClient] = {}
    _initialized: bool = False

    @classmethod
    def _ensure_defaults(cls) -> None:
        if cls._initialized:
            return
        cls._registry["worker"] = LLMClient(
            api_key=WORKER_API_KEY,
            base_url=WORKER_BASE_URL,
            default_model=WORKER_MODEL,
            name="worker",
        )
        cls._registry["intent"] = LLMClient(
            api_key=INTENT_API_KEY,
            base_url=INTENT_BASE_URL,
            default_model=INTENT_MODEL,
            name="intent",
        )
        cls._initialized = True

    @classmethod
    def get(cls, role: str = "worker") -> LLMClient:
        """
        按角色名获取客户端。
        未注册的 role 会抛出 KeyError。
        """
        cls._ensure_defaults()
        if role not in cls._registry:
            raise KeyError(
                f"LLMClient role '{role}' not registered. "
                f"Available: {list(cls._registry.keys())}"
            )
        return cls._registry[role]

    @classmethod
    def register(cls, role: str, client: LLMClient) -> None:
        """注册/覆盖一个自定义客户端。"""
        cls._registry[role] = client

    @classmethod
    def list_roles(cls) -> List[str]:
        cls._ensure_defaults()
        return list(cls._registry.keys())


# ──────────────────────────────────────────────────────────────────────────────
# 模块级快捷函数（向后兼容旧调用代码）
# ──────────────────────────────────────────────────────────────────────────────

def chat_completion(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    temperature: float = 0.3,
    max_tokens: int = 1024,
    **kwargs: Any,
) -> str:
    """使用 worker 客户端完成 chat completion（向后兼容）。"""
    return LLMClientFactory.get("worker").chat(
        messages=messages,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs,
    )


def extract_fields_via_llm(
    conversation_text: str,
    field_descriptions: Dict[str, str],
) -> Dict[str, Optional[str]]:
    """使用 worker 客户端提取字段（向后兼容）。"""
    return LLMClientFactory.get("worker").extract_fields(
        conversation_text=conversation_text,
        field_descriptions=field_descriptions,
    )
