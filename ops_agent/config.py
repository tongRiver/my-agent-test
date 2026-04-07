"""
config.py
---------
全局配置。
将 OPENAI_API_KEY / OPENAI_BASE_URL 设置为环境变量，
或直接在此处修改默认值。
"""
import os

# ── LLM 配置 ──────────────────────────────────────────────────────────────────
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "sk-v9PrlxxsZaQMF21L1694Be822bB746DbBd28736fEf87960b")
OPENAI_BASE_URL: str = os.getenv("OPENAI_BASE_URL", "https://aihubmix.com/v1")
LLM_MODEL: str = os.getenv("LLM_MODEL", "coding-glm-5.1-free")

# ── 路径配置 ───────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")   # 每个 session 的 JSON 存档
TICKETS_DIR = os.path.join(DATA_DIR, "tickets")     # 生成的工单 JSON

# ── 会话配置 ───────────────────────────────────────────────────────────────────
MAX_HISTORY_MESSAGES = 20   # 每个 session 保留的最大消息条数
SESSION_TIMEOUT_MINUTES = 60  # 超时后视为新会话
