"""
config.py
---------
全局配置。支持两套独立的 LLM 配置：
  - 主 LLM（worker_llm）：用于信息提取、SOP 对话生成
  - 意图识别 LLM（intent_llm）：用于意图分类，可单独配置不同接口/模型

通过环境变量覆盖，或直接修改此文件默认值。

环境变量速查
-----------
主 LLM:
  WORKER_API_KEY        (旧名 OPENAI_API_KEY 仍兼容)
  WORKER_BASE_URL       (旧名 OPENAI_BASE_URL 仍兼容)
  WORKER_MODEL          (旧名 LLM_MODEL 仍兼容)

意图识别 LLM（不配置则自动回落到主 LLM）:
  INTENT_API_KEY
  INTENT_BASE_URL
  INTENT_MODEL
"""
import os

# ── 主 LLM（Worker）配置 ──────────────────────────────────────────────────────
WORKER_API_KEY: str = (
    os.getenv("WORKER_API_KEY")
    # or os.getenv("OPENAI_API_KEY", "sk-v9PrlxxsZaQMF21L1694Be822bB746DbBd28736fEf87960b")
    or os.getenv("OPENAI_API_KEY", "ms-d5c58678-84c1-4276-819a-cbb7a156cd98")
    # ms-d5c58678-84c1-4276-819a-cbb7a156cd98
)
WORKER_BASE_URL: str = (
    os.getenv("WORKER_BASE_URL")
    # or os.getenv("OPENAI_BASE_URL", "https://aihubmix.com/v1")
    or os.getenv("OPENAI_BASE_URL", "https://api-inference.modelscope.cn/v1")
    # https://api-inference.modelscope.cn/v1
)
WORKER_MODEL: str = (
    os.getenv("WORKER_MODEL")
    or os.getenv("LLM_MODEL", "ZhipuAI/GLM-5")
)

# ── 意图识别 LLM（Intent）配置 ────────────────────────────────────────────────
# 不配置则 fallback 到主 LLM
INTENT_API_KEY: str = os.getenv("INTENT_API_KEY", "") or WORKER_API_KEY
INTENT_BASE_URL: str = os.getenv("INTENT_BASE_URL", "") or WORKER_BASE_URL
INTENT_MODEL: str = os.getenv("INTENT_MODEL", "") or WORKER_MODEL

# ── 路径配置 ───────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")
TICKETS_DIR = os.path.join(DATA_DIR, "tickets")
INTENTS_CONFIG_PATH = os.path.join(BASE_DIR, "intents.yml")

# ── 会话配置 ───────────────────────────────────────────────────────────────────
MAX_HISTORY_MESSAGES = 20
SESSION_TIMEOUT_MINUTES = 60

# ── 兼容旧变量名（供旧代码直接 import）──────────────────────────────────────────
OPENAI_API_KEY = WORKER_API_KEY
OPENAI_BASE_URL = WORKER_BASE_URL
LLM_MODEL = WORKER_MODEL
