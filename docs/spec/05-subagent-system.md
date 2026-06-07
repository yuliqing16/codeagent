# 第 5 章：子代理系统 (SubAgent System)

> 本文档为 CodeFlow 跨语言迁移规格说明的第 5 章，定义子代理架构、数据结构、生命周期、工具限制、上下文隔离、执行模式和辅助组件。

---

## 5.1 架构

```
SubAgentSystem
  ├── AgentRegistry (槽位管理, max_threads, max_depth)
  ├── MessageChannel (跨代理消息传递)
  ├── CompletionWatcher (完成事件监听)
  ├── AgentRoleLoader (角色配置加载)
  └── SubAgentThread (实际执行线程)
```

---

## 5.2 关键数据结构

| 结构 | 字段 | 说明 |
|------|------|------|
| `AgentRoleConfig` | name, description, instructions, model, tools, allow_writes, max_turns, timeout, fork_turns, nickname | 角色配置 |
| `SubAgentTaskHandle` | task_id, path, status, event | 任务句柄 |
| `SubAgentResult` | task_id, content, success, error, tool_calls_count, turns_used, files_read, files_changed | 执行结果 |
| `SubAgentEvent` | task_id, event_type, data, description, subagent_type | 事件通知 |
| `AgentStatus` | PENDING → INITIALIZING → RUNNING → COMPLETED/ERRORED/CANCELLED/TIMED_OUT | 状态机 |

---

## 5.3 子代理生命周期

```
  ┌──────────┐
  │ PENDING  │
  └────┬─────┘
       │ reserve()
       ▼
  ┌──────────────┐
  │ INITIALIZING │
  └──────┬───────┘
         │
    ┌────┴────┐
    ▼         ▼
┌────────┐ ┌──────────┐
│ RUNNING│ │ ERRORED  │←──────┐
└───┬────┘ └──────────┘       │
    │           ▲              │
    ├───────┐   │              │
    ▼       │   │              │
┌────────┐ │   │              │
│COMPLETED│  │  │              │
└────────┘  │  │              │
    ▲       │  │              │
    │  ┌────────┐  ┌──────────┐ │
    │  │TIMED_OUT│  │CANCELLED│ │
    │  └────────┘  └──────────┘ │
    │                           │
    └─── 终端状态 (TERMINAL) ───┘
```

---

## 5.4 工具限制

SubAgent 排除以下工具：Agent, spawn_agent, wait_agents, send_message, followup_task, close_agent, list_agents, AskUserQuestion, EnterPlanMode, ExitPlanMode, Skill, activate_skill, Monitor

默认只开放只读工具；`allow_writes=true` 时允许文件写入和进程执行。

---

## 5.5 上下文隔离

- SubAgent 获得与父代理相同的稳定前缀（system prompt + project docs + overlays + env vars）
- 不继承对话历史和加载文件（避免上下文膨胀）
- 可通过 `fork_turns` 参数选择性继承父代理最近 N 轮对话
- 工具注册表独立克隆，read_tracker 和 read_mtimes 独立

---

## 5.6 执行模式

| 模式 | 工具 | 说明 |
|------|------|------|
| 同步子代理 | Agent | 阻塞等待结果 |
| 后台子代理 | spawn_agent + wait_agents | 异步启动，稍后收集 |
| 消息传递 | send_message / followup_task | 向运行中的子代理发消息 |
| 关闭 | close_agent | 强制停止子代理 |
| 列举 | list_agents | 列出活跃子代理 |

---

## 5.7 配置

| 配置项 | 默认值 |
|--------|--------|
| max_threads | 6 |
| max_depth | 1 |
| default_max_turns | 50 |
| default_timeout | 1800s |

---

## 5.8 辅助组件

| 组件 | 职责 |
|------|------|
| `SpawnTree` | 维护父子代理关系图，支持取消子树、计算深度、获取所有后代 |
| `MessageChannel` | 异步消息队列，支持 send/receive/drain/cleanup |
| `AgentRoleLoader` | 加载内置角色 + TOML 自定义角色（来自 `~/.codeflow/agents/*.toml` 和 `./.codeflow/agents/*.toml`） |
| `CompletionWatcher` | 监听子代理完成事件，支持 await 等待 |

---

*上一章：[04-agent-layer.md](04-agent-layer.md) — 代理层*
*下一章：[06-tools-layer.md](06-tools-layer.md) — 工具层*
