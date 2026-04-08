"""
tools/ticket_tools.py
---------------------
工单生成工具。
在真实场景中，这里会调用企业内部 ITSM / 飞书消息 API。
当前实现：将工单写入 data/tickets/{ticket_id}.json，并打印模拟发送日志。

工单 JSON 字段设计
==================
{
  "ticket_id":       "uuid4",
  "ticket_type":     "nas_permission | access_control",
  "status":          "pending | processing | done | rejected",
  "created_at":      "ISO8601",
  "updated_at":      "ISO8601",
  "submitter": {
      "user_id":   "用户工号/邮箱",
      "user_name": "用户姓名"
  },
  "assignee": {
      "role":    "网盘管理员 | 门禁系统管理员",
      "contact": "模拟联系方式"
  },
  "details": {
      // 网盘: {"nas_ip": "...", "nas_directory": "..."}
      // 门禁: {"problem_description": "..."}
  },
  "resolution":  null,   // 处理结果（待填充）
  "feishu_notification_sent": false
}
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from ops_agent_v2.config import TICKETS_DIR

os.makedirs(TICKETS_DIR, exist_ok=True)


def _now_iso() -> str:
    return datetime.now().isoformat()


# ──────────────────────────────────────────────────────────────────────────────
# 内部帮助函数
# ──────────────────────────────────────────────────────────────────────────────

def _save_ticket(ticket: Dict[str, Any]) -> str:
    path = os.path.join(TICKETS_DIR, f"{ticket['ticket_id']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(ticket, f, ensure_ascii=False, indent=2)
    return path


def _mock_feishu_push(assignee_role: str, ticket_id: str, summary: str) -> None:
    """模拟飞书消息推送给管理员。"""
    print(f"\n[飞书推送] ➜ 收件人：{assignee_role}")
    print(f"  工单号：{ticket_id}")
    print(f"  内容：{summary}")
    print(f"  时间：{_now_iso()}\n")


# ──────────────────────────────────────────────────────────────────────────────
# 公开工具函数（供 LangGraph 节点调用）
# ──────────────────────────────────────────────────────────────────────────────

def create_nas_permission_ticket(
    user_id: str,
    user_name: str,
    nas_ip: str,
    nas_directory: str,
) -> Dict[str, Any]:
    """
    生成网盘权限申请工单。

    Args:
        user_id:        申请人工号/邮箱
        user_name:      申请人姓名
        nas_ip:         网盘服务器 IP，如 192.168.1.10
        nas_directory:  申请目录，如 开发部/开发一组

    Returns:
        包含 ticket_id 和提示文本的字典
    """
    ticket_id = "NAS-" + str(uuid.uuid4())[:8].upper()
    ticket: Dict[str, Any] = {
        "ticket_id": ticket_id,
        "ticket_type": "nas_permission",
        "status": "pending",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "submitter": {
            "user_id": user_id,
            "user_name": user_name,
        },
        "assignee": {
            "role": "网盘管理员",
            "contact": "nas-admin@company.com",
        },
        "details": {
            "nas_ip": nas_ip,
            "nas_directory": nas_directory,
        },
        "resolution": None,
        "feishu_notification_sent": True,
    }
    path = _save_ticket(ticket)

    summary = (
        f"用户 {user_name}（{user_id}）申请网盘权限：\n"
        f"  IP 地址：{nas_ip}\n"
        f"  目录：{nas_directory}\n"
        f"  工单已保存至：{path}"
    )
    _mock_feishu_push("网盘管理员", ticket_id, summary)

    return {
        "ticket_id": ticket_id,
        "message": (
            f"工单 {ticket_id} 已提交给网盘管理员。"
            "请留意飞书消息，管理员会通过飞书推送您的账号和密码。"
        ),
        "ticket": ticket,
    }


def create_access_control_ticket(
    user_id: str,
    user_name: str,
    problem_description: str,
) -> Dict[str, Any]:
    """
    生成门禁权限申请工单。

    Args:
        user_id:             申请人工号/邮箱
        user_name:           申请人姓名
        problem_description: 用户描述的门禁问题

    Returns:
        包含 ticket_id 和提示文本的字典
    """
    ticket_id = "ACC-" + str(uuid.uuid4())[:8].upper()
    ticket: Dict[str, Any] = {
        "ticket_id": ticket_id,
        "ticket_type": "access_control",
        "status": "pending",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "submitter": {
            "user_id": user_id,
            "user_name": user_name,
        },
        "assignee": {
            "role": "门禁系统管理员",
            "contact": "access-admin@company.com",
        },
        "details": {
            "problem_description": problem_description,
        },
        "resolution": None,
        "feishu_notification_sent": True,
    }
    path = _save_ticket(ticket)

    summary = (
        f"用户 {user_name}（{user_id}）提交门禁问题工单：\n"
        f"  问题描述：{problem_description}\n"
        f"  工单已保存至：{path}"
    )
    _mock_feishu_push("门禁系统管理员", ticket_id, summary)

    return {
        "ticket_id": ticket_id,
        "message": (
            f"工单 {ticket_id} 已提交给门禁系统管理员。"
            "请留意飞书消息，管理员会通过飞书推送处理结果。"
        ),
        "ticket": ticket,
    }


def create_generic_ticket(
    user_id: str,
    user_name: str,
    ticket_type: str,
    display_name: str,
    details: Dict[str, Any],
    assignee_role: str = "运维负责人",
    ticket_prefix: str = "OPS",
) -> Dict[str, Any]:
    """
    通用工单生成函数，供 StubTicketHandler / StubHybridHandler 等使用。

    Args:
        user_id:       申请人工号
        user_name:     申请人姓名
        ticket_type:   意图 id（作为 ticket_type 字段）
        display_name:  意图展示名（用于通知文本）
        details:       工单详情字典（任意字段）
        assignee_role: 负责人角色名
        ticket_prefix: 工单号前缀（默认 OPS）

    Returns:
        {"ticket_id": ..., "message": ..., "ticket": ...}
    """
    ticket_id = ticket_prefix + "-" + str(uuid.uuid4())[:8].upper()
    ticket: Dict[str, Any] = {
        "ticket_id": ticket_id,
        "ticket_type": ticket_type,
        "status": "pending",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "submitter": {"user_id": user_id, "user_name": user_name},
        "assignee": {"role": assignee_role, "contact": f"{ticket_type}-admin@company.com"},
        "details": details,
        "resolution": None,
        "feishu_notification_sent": True,
    }
    path = _save_ticket(ticket)

    summary = (
        f"用户 {user_name}（{user_id}）提交【{display_name}】工单：\n"
        + "\n".join(f"  {k}：{v}" for k, v in details.items())
        + f"\n  工单已保存至：{path}"
    )
    _mock_feishu_push(assignee_role, ticket_id, summary)

    return {
        "ticket_id": ticket_id,
        "message": (
            f"工单 {ticket_id} 已提交给{assignee_role}。"
            "请留意飞书消息推送处理结果。"
        ),
        "ticket": ticket,
    }


def get_ticket(ticket_id: str) -> Optional[Dict[str, Any]]:
    """根据 ticket_id 读取工单详情。"""
    path = os.path.join(TICKETS_DIR, f"{ticket_id}.json")
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
