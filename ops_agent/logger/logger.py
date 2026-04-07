#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2026/4/7 21:14
# @Author  : pym
# @File    : logger.py
# @Project : zm-agent-session-test
# @Desc    : 此处填写文件描述

# logger.py
import sys
from datetime import datetime

# 日志级别
LEVELS = {
    "DEBUG": 10,
    "INFO": 20,
    "WARNING": 30,
    "ERROR": 40,
}

# 当前日志级别（可调）
CURRENT_LEVEL = LEVELS["DEBUG"]

# 是否开启颜色
USE_COLOR = True

# ANSI 颜色
COLORS = {
    "DEBUG": "\033[94m",    # 蓝
    "INFO": "\033[92m",     # 绿
    "WARNING": "\033[93m",  # 黄
    "ERROR": "\033[91m",    # 红
    "RESET": "\033[0m",
}


def _get_timestamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _format(level: str, msg: str):
    timestamp = _get_timestamp()
    return f"[{timestamp}] [{level}] {msg}"


def _print(level: str, msg: str):
    if LEVELS[level] < CURRENT_LEVEL:
        return

    formatted = _format(level, msg)

    if USE_COLOR:
        color = COLORS.get(level, "")
        reset = COLORS["RESET"]
        print(f"{color}{formatted}{reset}")
    else:
        print(formatted)


# 对外暴露的函数
def DEBUG(msg: str):
    _print("DEBUG", msg)


def INFO(msg: str):
    _print("INFO", msg)


def WARNING(msg: str):
    _print("WARNING", msg)


def ERROR(msg: str):
    _print("ERROR", msg)