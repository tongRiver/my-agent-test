"""
intent/intent_model.py
----------------------
意图数据模型。
从 intents.yml 解析后统一存储为 IntentDefinition 对象。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class IntentDefinition:
    """
    一条意图配置的完整描述。

    Attributes:
        id          : 意图唯一标识（snake_case），路由键
        display_name: 面向用户的展示名称
        category    : 大类（ticket / kb / hybrid / escalation）
        handler     : Handler 实现类的完整 Python 路径（用于动态加载）
        description : 意图说明（供 LLM 分类 prompt 使用）
        examples    : few-shot 示例话术
        greeting    : 识别到意图后对用户的第一句回复
        enabled     : 是否启用
    """

    id: str
    display_name: str
    category: str                  # ticket | kb | hybrid | escalation
    handler: str                   # 完整 Python 模块路径
    description: str
    examples: List[str] = field(default_factory=list)
    greeting: str = "好的，请告诉我更多信息。"
    enabled: bool = True

    def to_prompt_snippet(self) -> str:
        """
        生成供 LLM 意图识别 prompt 使用的单条描述文本。
        格式：
          - {id}: {display_name}
            说明：{description}
            示例："{ex1}" / "{ex2}"
        """
        example_str = " / ".join(f'"{e}"' for e in self.examples[:3])
        lines = [
            f"- {self.id}: {self.display_name}",
            f"  说明：{self.description}",
        ]
        if example_str:
            lines.append(f"  用户可能会说：{example_str}")
        return "\n".join(lines)
