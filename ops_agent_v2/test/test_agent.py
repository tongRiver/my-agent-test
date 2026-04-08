"""
test_agent.py
-------------
集成测试脚本：验证多用户 + 多会话 + LLM 意图识别 + 多意图类型。

运行方式：
    cd e:/claw/workspace/Claw
    python test_agent.py

前置条件：
    配置 LLM（PowerShell）：
        $env:WORKER_API_KEY   = "sk-..."
        $env:WORKER_BASE_URL  = "https://api.openai.com/v1"
        $env:WORKER_MODEL     = "gpt-4o-mini"
        # 意图识别 LLM 不配置则自动使用 worker LLM
        # $env:INTENT_API_KEY  = "sk-..."
        # $env:INTENT_BASE_URL = "..."
        # $env:INTENT_MODEL    = "..."

测试场景概览：
    1. 网盘申请（分步提供 IP + 目录）
    2. 门禁申请（一次性完整描述）
    3. LLM 多轮意图澄清（先说"你好"→ 再说具体需求）
    4. 设备申请（stub handler，ticket 类）
    5. 蓝屏问题（stub handler，hybrid 类）
    6. 人工转接（escalation 类）
    7. 未知意图 fallback 对话
    8. 多用户并发会话隔离验证
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ops_agent_v2.agent import OpsAgent
from ops_agent_v2.memory.session_store import list_user_sessions
from ops_agent_v2.logger.logger import INFO, DEBUG, WARNING, ERROR

SEP = "=" * 60
SEP_THIN = "-" * 40


def hprint(title: str) -> None:
    print(f"\n{SEP}")
    print(title)
    print(SEP)


def print_turn(user_name: str, role: str, text: str) -> None:
    tag = f"[{user_name}]" if role == "user" else "[Agent]"
    print(f"\n{tag} {text}")


def simulate_conversation(
    agent: OpsAgent,
    user_id: str,
    user_name: str,
    turns: list,
    new_session: bool = True,
    delay: float = 0.2,
) -> None:
    """
    模拟一段多轮对话。
    turns: [(user_msg, comment), ...]  comment 为空字符串时不打印注释行
    """
    for msg, comment in turns:
        if comment:
            print(f"\n  # {comment}")
        print_turn(user_name, "user", msg)
        reply = agent.chat(
            user_id=user_id,
            message=msg,
            user_name=user_name,
            new_session=new_session,
        )
        new_session = False
        print_turn(user_name, "agent", reply)
        time.sleep(delay)

    info = agent.get_session_info(user_id)
    if info:
        print(f"\n  [Session] intent={info['intent']}  "
              f"status={info['status']}  "
              f"ticket={info['ticket_id']}  "
              f"msgs={info['message_count']}  "
              f"intent_phase_msgs={info['intent_phase_messages']}")


# ──────────────────────────────────────────────────────────────────────────────
# 场景定义
# ──────────────────────────────────────────────────────────────────────────────

def run_scenario_1(agent: OpsAgent) -> None:
    """网盘申请：分步提供 IP 和目录。"""
    hprint("场景 1：张三（emp001）- 网盘权限申请（分步提供信息）")
    simulate_conversation(
        agent, "emp001", "张三",
        turns=[
            ("我要申请网盘权限", "直接说明意图，LLM 应一轮确认"),
            ("IP 是 192.168.10.5", "只提供 IP，缺少目录"),
            ("目录是 研发部/后端组", "提供目录，信息完整 → 提交工单"),
        ],
    )


def run_scenario_2(agent: OpsAgent) -> None:
    """门禁申请：一次性描述问题。"""
    hprint("场景 2：李四（emp002）- 门禁问题申请（完整描述）")
    simulate_conversation(
        agent, "emp002", "李四",
        turns=[
            ("门禁申请", "意图触发"),
            ("我在 3 楼研发区的门禁刷卡没有反应，已经持续两天了",
             "完整描述 → 提交工单"),
        ],
    )


def run_scenario_3(agent: OpsAgent) -> None:
    """LLM 多轮意图澄清：用户先打招呼，再说需求。"""
    hprint("场景 3：赵六（emp006）- LLM 多轮意图澄清（先说你好）")
    simulate_conversation(
        agent, "emp006", "赵六",
        turns=[
            ("嗨，在吗？", "打招呼，意图不明，LLM 应追问"),
            ("我遇到了一些问题", "仍然模糊，LLM 继续追问"),
            ("我的门禁刷不了", "意图明确 → 路由到 access_control"),
            ("3楼东侧闸机刷卡无反应，今天刚出现的", "完整描述 → 提交工单"),
        ],
    )


def run_scenario_4(agent: OpsAgent) -> None:
    """设备申请（StubTicketHandler）。"""
    hprint("场景 4：王五（emp003）- 显示器/电脑申请（ticket stub）")
    simulate_conversation(
        agent, "emp003", "王五",
        turns=[
            ("我想申请一台额外的显示器", "触发 device_request 意图"),
            ("主要是做双屏开发用，型号不限，27寸及以上即可", "提供足够描述 → 提交工单"),
        ],
    )


def run_scenario_5(agent: OpsAgent) -> None:
    """蓝屏问题（StubHybridHandler：KB + Ticket 混合）。"""
    hprint("场景 5：陈七（emp007）- 蓝屏问题（hybrid：KB + Ticket）")
    simulate_conversation(
        agent, "emp007", "陈七",
        turns=[
            ("电脑蓝屏了", "触发 bsod_issue 意图"),
            ("反复出现蓝屏，错误代码是 MEMORY_MANAGEMENT，已经出现三次了",
             "提供描述 → KB 查询 + 提交工单"),
        ],
    )


def run_scenario_6(agent: OpsAgent) -> None:
    """人工转接（StubEscalationHandler）。"""
    hprint("场景 6：孙八（emp008）- 紧急情况，人工转接")
    simulate_conversation(
        agent, "emp008", "孙八",
        turns=[
            ("马上要开大会，会议室的大屏幕突然黑屏了，很紧急！",
             "紧急场景 → 触发 escalation 直接转人工"),
        ],
    )


def run_scenario_7(agent: OpsAgent) -> None:
    """未知意图 fallback。"""
    hprint("场景 7：周九（emp009）- 未知意图 fallback 对话")
    simulate_conversation(
        agent, "emp009", "周九",
        turns=[
            ("公司 VPN 怎么配置？", "意图未在注册表，fallback 通用对话"),
        ],
    )


def run_scenario_8(agent: OpsAgent) -> None:
    """多用户并发会话隔离验证。"""
    hprint("场景 8：多用户并发，验证会话隔离")
    print("\n  # emp001 和 emp002 交替对话，各自 session 应独立")

    # emp001 开始网盘申请
    reply = agent.chat("emp010", "郑十", "我要申请共享盘权限", new_session=True)
    print_turn("郑十(emp010)", "agent", reply)

    # emp011 开始门禁申请
    reply = agent.chat("emp011", "吴十一", "我的门禁有问题", new_session=True)
    print_turn("吴十一(emp011)", "agent", reply)

    # emp010 继续提供信息
    reply = agent.chat("emp010", "郑十", "IP 是 172.16.0.5")
    print_turn("郑十(emp010)", "agent", reply)

    # emp011 继续提供信息
    reply = agent.chat("emp011", "吴十一", "2楼西区门禁刷卡显示权限不足，今早刚开始的")
    print_turn("吴十一(emp011)", "agent", reply)

    # emp010 继续提供目录
    reply = agent.chat("emp010", "郑十", "目录是 财务部/凭证")
    print_turn("郑十(emp010)", "agent", reply)

    # 打印两个 session 状态
    for uid, name in [("emp010", "郑十"), ("emp011", "吴十一")]:
        info = agent.get_session_info(uid)
        if info:
            print(f"\n  [{name} Session] intent={info['intent']}  "
                  f"status={info['status']}  ticket={info['ticket_id']}")


# ──────────────────────────────────────────────────────────────────────────────
# 主流程
# ──────────────────────────────────────────────────────────────────────────────

def main() -> None:
    agent = OpsAgent()

    run_scenario_1(agent)
    run_scenario_2(agent)
    run_scenario_3(agent)
    run_scenario_4(agent)
    run_scenario_5(agent)
    run_scenario_6(agent)
    run_scenario_7(agent)
    run_scenario_8(agent)

    # ── Session 汇总 ──────────────────────────────────────────────────────────
    hprint("Session 汇总")
    all_users = [
        "emp001", "emp002", "emp003",
        "emp006", "emp007", "emp008",
        "emp009", "emp010", "emp011",
    ]
    for uid in all_users:
        sessions = list_user_sessions(uid)
        if not sessions:
            continue
        print(f"\n用户 {uid}：共 {len(sessions)} 个 session")
        for s in sessions:
            print(
                f"  id={s['session_id'][:8]}...  "
                f"intent={s['intent']}  "
                f"status={s['status']}  "
                f"ticket={s['ticket_id']}"
            )


if __name__ == "__main__":
    main()
