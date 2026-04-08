#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2026/4/8 21:49
# @Author  : pym
# @File    : conversation_logger.py
# @Project : zm-agent-session-test
# @Desc    : 此处填写文件描述

# conversation_logger.py
import os
from datetime import datetime

LOG_FILE = "chat_history.log"


def save_chat_log(user_id: str, user_name: str, role: str, message: str) -> None:
    """
    保存对话日志到本地文件。
    :param user_id: 用户ID
    :param user_name: 用户姓名
    :param role: 角色 ("user" 或 "agent")
    :param message: 对话内容
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # 格式化日志条目
    log_entry = f"[{timestamp}] [{user_name}({user_id})] [{role}]: {message}\n"

    try:
        # 使用追加模式(a)写入文件，保证多次对话不会覆盖
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(log_entry)
    except Exception as e:
        # 如果写入文件失败，可以考虑退化处理（此处直接忽略或抛出取决于具体业务）
        print(f"写入日志文件失败: {e}")