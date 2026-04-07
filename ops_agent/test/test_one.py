#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2026/4/7 17:47
# @Author  : pym
# @File    : test_one.py
# @Project : zm-agent-session-test
# @Desc    : 此处填写文件描述


"""
test_agent.py
-------------
测试脚本：验证多用户 + 多会话 + 两种申请流程。

运行方式：
    cd e:/claw/workspace/Claw
    python test_agent.py

前置条件：
    - 已在 ops_agent/config.py 或环境变量中配置 OPENAI_API_KEY / OPENAI_BASE_URL / LLM_MODEL
    - 已安装依赖：pip install langgraph openai

测试场景：
    1. 用户 emp001（张三）- 网盘权限申请（分步提供 IP 和目录）
    2. 用户 emp002（李四）- 门禁权限申请（一次性描述问题）
    3. 用户 emp001（张三）- 再次发起新会话测试会话隔离
    4. 用户 emp003（王五）- 意图未知的 fallback 对话
"""

import os
import sys
import time

# 确保 ops_agent 可导入
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ops_agent.agent import OpsAgent
from ops_agent.memory.session_store import list_user_sessions
from ops_agent.logger.logger import INFO, DEBUG, WARNING

SEP = "=" * 60


def print_turn(user_name: str, role: str, text: str) -> None:
    tag = f"[{user_name}]" if role == "user" else "[Agent]"
    # print(f"\n{tag} {text}")
    DEBUG(f"\n{tag} {text}")


def simulate_conversation(
    agent: OpsAgent,
    user_id: str,
    user_name: str,
    turns: list[tuple[str, str]],
    new_session: bool = False,
) -> None:
    """模拟一段多轮对话。turns: [(user_msg, comment), ...]"""
    for msg, comment in turns:
        if comment:
            print(f"\n  # {comment}")
        print_turn(user_name, "user", msg)
        reply = agent.chat(user_id=user_id, message=msg, user_name=user_name, new_session=new_session)
        new_session = False   # 只有第一轮 new_session=True
        print_turn(user_name, "agent", reply)
        INFO("sleep(3)")
        time.sleep(3)   # 略微延迟，便于观察输出

    # 打印 session 状态
    info = agent.get_session_info(user_id)
    if info:
        # print(f"\n  [Session 状态] {info}")
        WARNING(f"\n  [Session 状态] {info}")


# ──────────────────────────────────────────────────────────────────────────────
# 主测试流程
# ──────────────────────────────────────────────────────────────────────────────

def main() -> None:
    agent = OpsAgent()

    # ── 场景 1：网盘权限申请（分步提供信息）────────────────────────────────────
    print(f"\n{SEP}")
    print("场景 1：用户 张三（emp001）- 网盘权限申请（分步提供信息）")
    print(SEP)

    simulate_conversation(
        agent,
        user_id="emp001",
        user_name="张三",
        # turns=[
        #     ("我要申请网盘权限", "首轮：触发意图识别"),
        #     ("IP 是 192.168.10.5", "第二轮：只提供 IP，目录缺失"),
        #     ("目录是 研发部/后端组", "第三轮：提供目录，信息完整 → 提交工单"),
        # ],
        turns=[
            ("我要申请网盘权限，IP 是这个 192.168.10.5", "第一轮：触发意图识别，提供IP"),
            ("目录是 研发部/视觉组/后端开发/Filpper项目/v1.1.0", "第二轮：提供目录，信息完整 → 提交工单"),
        ],
        new_session=True,
    )

    # ── 场景 2：门禁权限申请（一次性描述问题）───────────────────────────────────
    print(f"\n{SEP}")
    print("场景 2：用户 李四（emp002）- 门禁权限申请（完整描述）")
    print(SEP)

    simulate_conversation(
        agent,
        user_id="emp002",
        user_name="李四",
        turns=[
            ("门禁申请", "首轮：触发门禁意图"),
            ("我在 3 楼研发区的门禁刷卡没有反应，已经持续两天了", "第二轮：提供完整描述 → 提交工单"),
        ],
        new_session=True,
    )
    #
    # # ── 场景 3：网盘申请-缺少完整信息需要多次追问 ──────────────────────────────
    # print(f"\n{SEP}")
    # print("场景 3：用户 emp001（张三）- 新会话，网盘申请（信息不完整多轮追问）")
    # print(SEP)
    #
    # simulate_conversation(
    #     agent,
    #     user_id="emp001",
    #     user_name="张三",
    #     turns=[
    #         ("帮我申请共享盘权限", "新会话：意图识别"),
    #         ("不知道 IP 是多少", "没有提供 IP，agent 应继续追问"),
    #         ("IP 是 10.0.0.1，目录是 人事部/档案", "同时提供两个信息 → 应直接提交工单"),
    #     ],
    #     new_session=True,
    # )
    #
    # # ── 场景 4：未知意图 fallback ─────────────────────────────────────────────
    # print(f"\n{SEP}")
    # print("场景 4：用户 王五（emp003）- 未识别意图（fallback 对话）")
    # print(SEP)
    #
    # simulate_conversation(
    #     agent,
    #     user_id="emp003",
    #     user_name="王五",
    #     turns=[
    #         ("你好，我想问一下公司 VPN 怎么配置", "意图未识别 → fallback 通用对话"),
    #     ],
    #     new_session=True,
    # )

    # # ── 汇总：显示所有用户的 session 列表 ─────────────────────────────────────
    # print(f"\n{SEP}")
    # print("Session 汇总")
    # print(SEP)
    # for uid in ["emp001", "emp002", "emp003"]:
    #     sessions = list_user_sessions(uid)
    #     print(f"\n用户 {uid}：共 {len(sessions)} 个 session")
    #     for s in sessions:
    #         print(
    #             f"  session_id={s['session_id'][:8]}...  "
    #             f"intent={s['intent']}  status={s['status']}  "
    #             f"ticket={s['ticket_id']}"
    #         )




if __name__ == "__main__":
    main()
