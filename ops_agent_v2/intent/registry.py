"""
intent/registry.py
------------------
意图注册表（IntentRegistry）。

职责：
  1. 从 intents.yml 加载所有意图定义
  2. 按 id 提供 IntentDefinition 查询
  3. 动态实例化对应的 Handler 类（懒加载 + 缓存）
  4. 提供生成 LLM prompt 所需的意图列表文本

设计原则（开闭原则）：
  - 新增意图只需在 intents.yml 中添加一条配置 + 创建对应 Handler 类
  - 不需要修改 IntentRegistry 或 Agent 路由代码
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Dict, List, Optional

import yaml

from ops_agent_v2.config import INTENTS_CONFIG_PATH
from ops_agent_v2.intent.intent_model import IntentDefinition

if TYPE_CHECKING:
    from ops_agent_v2.handlers.base_handler import BaseHandler


class IntentRegistry:
    """
    意图注册表单例。

    使用方式：
        registry = IntentRegistry.instance()
        intent_def = registry.get("nas_permission")
        handler = registry.get_handler("nas_permission")
        prompt_text = registry.build_intent_list_prompt()
    """

    _instance: Optional["IntentRegistry"] = None

    def __init__(self) -> None:
        self._intents: Dict[str, IntentDefinition] = {}
        self._handler_cache: Dict[str, "BaseHandler"] = {}
        self._load()

    @classmethod
    def instance(cls) -> "IntentRegistry":
        """获取全局单例（懒初始化）。"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def reload(cls) -> "IntentRegistry":
        """强制重新加载配置（用于测试 / 热更新）。"""
        cls._instance = cls()
        return cls._instance

    # ── 加载 ──────────────────────────────────────────────────────────────────

    def _load(self) -> None:
        with open(INTENTS_CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)

        for item in raw.get("intents", []):
            if not item.get("enabled", True):
                continue
            defn = IntentDefinition(
                id=item["id"],
                display_name=item["display_name"],
                category=item["category"],
                handler=item["handler"],
                description=item["description"],
                examples=item.get("examples", []),
                greeting=item.get("greeting", "好的，请告诉我更多信息。"),
                enabled=True,
            )
            self._intents[defn.id] = defn

    # ── 查询 ──────────────────────────────────────────────────────────────────

    def get(self, intent_id: str) -> Optional[IntentDefinition]:
        """按 id 获取意图定义，不存在返回 None。"""
        return self._intents.get(intent_id)

    def all(self) -> List[IntentDefinition]:
        """返回所有已启用的意图定义列表（按 yml 顺序）。"""
        return list(self._intents.values())

    def ids(self) -> List[str]:
        return list(self._intents.keys())

    # ── Handler 工厂 ──────────────────────────────────────────────────────────

    def get_handler(self, intent_id: str) -> Optional["BaseHandler"]:
        """
        按意图 id 动态加载并缓存 Handler 实例。
        Handler 类通过 IntentDefinition.handler 字段的完整模块路径导入。
        """
        if intent_id not in self._intents:
            return None

        if intent_id not in self._handler_cache:
            defn = self._intents[intent_id]
            handler_instance = self._load_handler(defn)
            self._handler_cache[intent_id] = handler_instance

        return self._handler_cache[intent_id]

    @staticmethod
    def _load_handler(defn: IntentDefinition) -> "BaseHandler":
        """动态 import Handler 类并实例化。"""
        module_path, class_name = defn.handler.rsplit(".", 1)

        # print(module_path)
        # module_path = 'ops_agent_v2.handlers.nas_handler'

        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)
        return cls(defn)

    # ── Prompt 生成 ───────────────────────────────────────────────────────────

    def build_intent_list_prompt(self) -> str:
        """
        生成供 LLM 意图识别使用的意图列表文本。
        包含所有已启用意图的 id、名称、描述和示例。
        """
        lines = ["以下是所有支持的服务意图：\n"]
        for defn in self._intents.values():
            lines.append(defn.to_prompt_snippet())
        lines.append("\n另外还有一个特殊值：")
        lines.append("- unknown: 无法归入任何上述意图，或用户尚未说明具体需求")
        return "\n".join(lines)
