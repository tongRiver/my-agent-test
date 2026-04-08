#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2026/4/8 21:50
# @Author  : pym
# @File    : test_chat.py
# @Project : zm-agent-session-test
# @Desc    : 此处填写文件描述

# main.py
import os
import sys

# 保证能找到同级或上级目录的包
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ops_agent_v2.agent import OpsAgent
from ops_agent_v2.memory.session_store import list_user_sessions
# 导入你指定的日志函数
from ops_agent_v2.logger.logger import INFO, DEBUG, WARNING, ERROR

# 导入上面写好的独立日志保存模块
from ops_agent_v2.logger.conversation_logger import save_chat_log


def main() -> None:
    # 初始化 Agent
    agent = OpsAgent()

    INFO("=" * 60)
    INFO("欢迎进入桌面运维 Agent 交互式控制台！")
    INFO("说明: 输入 'quit' 或 'exit' 退出对话；输入 '/info' 查看当前会话状态。")
    INFO("=" * 60)

    # 1. 配置当前交互的用户信息（可以按回车使用默认值）
    # user_id = input("请输入您的用户ID [默认: emp001]: ").strip() or "emp001"
    # user_name = input("请输入您的姓名 [默认: 张三]: ").strip() or "张三"

    user_id = "emp100"
    user_name = "pym"

    INFO(f"系统就绪。当前登录用户: {user_name} ({user_id})")
    INFO("-" * 60)

    new_session = True

    # 2. 开启多轮对话的主循环
    while True:
        try:
            # 接收控制台用户输入
            user_input = input(f"\n[{user_name}] > ").strip()
        except (KeyboardInterrupt, EOFError):
            INFO("\n检测到退出指令，结束对话。")
            break

        # 处理空输入
        if not user_input:
            continue

        # 处理退出指令
        if user_input.lower() in ["quit", "exit"]:
            INFO("感谢使用，再见！")
            break

        # 内置命令：查看当前用户的 Session 状态
        if user_input.lower() == "/info":
            info = agent.get_session_info(user_id)
            if info:
                INFO(f"[系统提示] 当前 Session 状态: Intent={info.get('intent', 'N/A')}, "
                     f"Status={info.get('status', 'N/A')}, Ticket={info.get('ticket_id', 'N/A')}")
            else:
                INFO("[系统提示] 当前没有活跃的 Session。")
            continue

        # 3. 将用户的输入保存到独立文件日志中
        save_chat_log(user_id, user_name, "user", user_input)

        # 4. 调用 Agent 处理消息
        # 第一轮对话为 True，之后置为 False 以保持上下文
        try:
            reply = agent.chat(
                user_id=user_id,
                message=user_input,
                user_name=user_name,
                new_session=new_session,
            )
            new_session = False  # 后续对话均属于同一个 session
        except Exception as e:
            ERROR(f"Agent 处理异常: {str(e)}")
            continue

        # 5. 通过指定的 INFO 函数打印 Agent 的回复到控制台
        INFO(f"[Agent] {reply}")

        # 6. 将 Agent 的回复也保存到独立文件日志中
        save_chat_log(user_id, "Agent", "agent", reply)


if __name__ == "__main__":
    main()