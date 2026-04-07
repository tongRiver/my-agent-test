# 桌面运维 Agent — 多用户多会话记忆 + LangGraph SOP

## 项目结构

```
Claw/
├── ops_agent/
│   ├── __init__.py
│   ├── config.py                  # 全局配置（LLM、路径、参数）
│   ├── agent.py                   # 主入口 Agent，处理路由 + 多用户 session 管理
│   │
│   ├── memory/
│   │   ├── __init__.py
│   │   └── session_store.py       # 多用户多会话持久化（JSON）+ metadata 设计
│   │
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── llm_client.py          # LLM 调用封装 + 字段提取工具
│   │   └── ticket_tools.py        # 工单生成工具（网盘/门禁）
│   │
│   ├── graphs/
│   │   ├── __init__.py
│   │   ├── intent_classifier.py   # 意图分类器（关键词 if-else，预留 LLM 接口）
│   │   ├── nas_graph.py           # 网盘权限申请 SOP（LangGraph）
│   │   └── access_graph.py        # 门禁权限申请 SOP（LangGraph）
│   │
│   └── data/
│       ├── sessions/              # 按用户分目录存储 session JSON
│       │   └── {user_id}/
│       │       └── {session_id}.json
│       └── tickets/               # 生成的工单 JSON
│           └── {ticket_id}.json
│
├── test_agent.py                  # 多场景集成测试
└── requirements.txt
```

---

## Session JSON metadata 字段说明

```json
{
  "session_id":      "uuid4 字符串，唯一标识一次会话",
  "user_id":         "用户工号/邮箱，用于隔离不同用户数据",
  "user_name":       "用户昵称，供 LLM prompt 使用",
  "intent":          "当前会话意图: null | 'nas_permission' | 'access_control'",
  "status":          "会话状态: 'active' | 'completed' | 'timeout'",
  "created_at":      "ISO8601 创建时间",
  "updated_at":      "ISO8601 最后更新时间（用于超时判断）",
  "messages": [
    {
      "role":        "system | human | assistant | tool",
      "content":     "消息文本",
      "timestamp":   "ISO8601",
      "tool_name":   "（仅 tool 角色）被调用的工具名称",
      "tool_result": "（仅 tool 角色）工具返回摘要"
    }
  ],
  "collected_fields": {
    "nas_ip":               "（网盘申请）服务器 IP",
    "nas_directory":        "（网盘申请）目录路径",
    "problem_description":  "（门禁申请）问题描述"
  },
  "ticket_id": "null 或生成的工单号（如 NAS-A1B2C3D4）"
}
```

---

## 工单 JSON metadata 字段说明

```json
{
  "ticket_id":    "工单唯一编号，格式 NAS-XXXXXXXX 或 ACC-XXXXXXXX",
  "ticket_type":  "nas_permission | access_control",
  "status":       "pending | processing | done | rejected",
  "created_at":   "ISO8601 创建时间",
  "updated_at":   "ISO8601 更新时间",
  "submitter": {
    "user_id":   "申请人工号",
    "user_name": "申请人姓名"
  },
  "assignee": {
    "role":    "网盘管理员 | 门禁系统管理员",
    "contact": "联系方式（模拟）"
  },
  "details": {
    "nas_ip":               "（网盘）服务器 IP",
    "nas_directory":        "（网盘）目录",
    "problem_description":  "（门禁）问题描述"
  },
  "resolution": null,
  "feishu_notification_sent": true
}
```

---

## 两个 SOP 的 LangGraph 流程图

### 网盘权限申请

```
[用户输入]
    ↓
[collect_info]  ← LLM 提取 nas_ip / nas_directory
    ↓
    ├─ 信息不完整 → [ask_user] → END（等待用户下一轮输入）
    │                              ↑ 用户再次输入
    └─ 信息完整   → [submit_ticket]（调用工单工具）
                        ↓
                   [notify_user]（LLM 生成通知语）
                        ↓
                       END
```

### 门禁权限申请

```
[用户输入]
    ↓
[collect_info]  ← LLM 提取 problem_description
    ↓
    ├─ 描述不足 → [ask_user] → END（等待用户下一轮输入）
    └─ 描述充分 → [submit_ticket]（调用工单工具）
                      ↓
                 [notify_user]（LLM 生成通知语）
                      ↓
                     END
```

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置 LLM

方式一：环境变量

```bash
# Windows PowerShell
$env:OPENAI_API_KEY = "sk-..."
$env:OPENAI_BASE_URL = "https://api.openai.com/v1"
$env:LLM_MODEL = "gpt-4o-mini"
```

方式二：直接修改 `ops_agent/config.py`

### 3. 运行测试

```bash
cd e:/claw/workspace/Claw
python test_agent.py
```

### 4. 在代码中使用

```python
from ops_agent.agent import OpsAgent

agent = OpsAgent()

# 用户 emp001 发起对话
reply = agent.chat(user_id="emp001", user_name="张三", message="我要申请网盘权限")
print(reply)

# 继续同一会话
reply = agent.chat(user_id="emp001", message="IP 是 192.168.1.10，目录是 研发部/后端")
print(reply)

# 另一个用户并发使用（独立 session）
reply2 = agent.chat(user_id="emp002", user_name="李四", message="门禁进不去")
print(reply2)
```

---

## 扩展指南

### 替换为 LLM 意图分类器

在 `ops_agent/graphs/intent_classifier.py` 中实现 `classify_intent_llm()`，
然后在 `agent.py` 中将 `classify_intent` 替换为 `classify_intent_llm`。

### 新增 SOP 流程

1. 在 `graphs/` 下新建 `xxx_graph.py`，按 `nas_graph.py` 的模式实现 LangGraph 图
2. 在 `intent_classifier.py` 中添加新意图关键词
3. 在 `agent.py` 的 `chat()` 方法路由处添加新意图分支
