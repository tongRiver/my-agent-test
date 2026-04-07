#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2026/4/7 21:42
# @Author  : pym
# @File    : test_mult.py
# @Project : zm-agent-session-test
# @Desc    : 此处填写文件描述

import os
import sys
import time
import threading

# 确保 ops_agent 可导入
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ops_agent.agent import OpsAgent
from ops_agent.logger.logger import INFO, DEBUG, WARNING, ERROR

SEP = "=" * 60


def print_turn(user_name: str, role: str, text: str) -> None:
    thread_name = threading.current_thread().name
    tag = f"[{thread_name}][{user_name}]" if role == "user" else f"[{thread_name}][Agent]"
    DEBUG(f"{tag} {text}")


def simulate_conversation(
    agent: OpsAgent,
    user_id: str,
    user_name: str,
    turns: list[tuple[str, str]],
    new_session: bool = False,
) -> None:
    try:
        thread_name = threading.current_thread().name
        INFO(f"[{thread_name}] >>> 开始会话 user={user_name} ({user_id})")

        for msg, comment in turns:
            if comment:
                INFO(f"[{thread_name}] # {comment}")

            print_turn(user_name, "user", msg)

            reply = agent.chat(
                user_id=user_id,
                message=msg,
                user_name=user_name,
                new_session=new_session
            )

            new_session = False
            print_turn(user_name, "agent", reply)

            time.sleep(1)  # 缩短一点，更容易看到交错

        info = agent.get_session_info(user_id)
        if info:
            WARNING(f"[{thread_name}] [Session 状态] {info}")

        INFO(f"[{thread_name}] <<< 结束会话 user={user_name}")

    except Exception as e:
        ERROR(f"[{thread_name}] ❌ 异常: {e}")


# ─────────────────────────────────────────────────────────────
# 并发测试主流程
# ─────────────────────────────────────────────────────────────

def main() -> None:
    agent = OpsAgent()

    print(f"\n{SEP}")
    print("并发场景：3个用户同时咨询客服")
    print(SEP)

    # 三个用户场景
    scenarios = [
        {
            "user_id": "emp001",
            "user_name": "张三",
            "turns": [
                ("我要申请网盘权限，IP 是这个 192.168.10.5", "提供IP"),
                ("目录是 研发部/视觉组/后端开发/Filpper项目/v1.1.0", "提供目录 → 提交"),
            ],
        },
        {
            "user_id": "emp002",
            "user_name": "李四",
            "turns": [
                ("门禁申请", "触发意图"),
                ("我在 3 楼研发区刷卡没反应", "描述问题"),
            ],
        },
        {
            "user_id": "emp003",
            "user_name": "王五",
            "turns": [
                ("帮我开通共享盘", "信息不足"),
                ("IP 是 10.0.0.8", "补充IP"),
                ("目录是 财务部/报表", "补充目录 → 提交"),
            ],
        },
    ]

    threads = []

    # 启动线程
    for i, sc in enumerate(scenarios):
        t = threading.Thread(
            target=simulate_conversation,
            name=f"UserThread-{i+1}",
            args=(
                agent,
                sc["user_id"],
                sc["user_name"],
                sc["turns"],
                True,
            ),
        )
        threads.append(t)
        t.start()

    # 等待全部完成
    for t in threads:
        t.join()

    print(f"\n{SEP}")
    print("所有并发会话结束")
    print(SEP)


if __name__ == "__main__":
    main()