# 第 2 章：架构总览

> 本文档为 CodeFlow 跨语言迁移规格说明的第 2 章，定义系统整体架构风格、分层结构、核心数据流和模块分解。

---

## 2.1 架构风格：分层微内核架构

CodeFlow 采用**分层微内核架构 (Layered Microkernel Architecture)**：

- **微内核**：Agent 核心编排 + 上下文管理器
- **插件**：工具系统（可注册的工具）+ 技能系统（SKILL.md 驱动）
- **分层**：表现层、命令层、代理层、工具层、模型层、基础层

---

## 2.2 分层架构图

```
┌─────────────────────────────────────────────────────────────┐
│                    表现层 (Presentation)                      │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐                  │
│  │   TUI    │  │   REPL   │  │ Headless │                  │
│  └──────────┘  └──────────┘  └──────────┘                  │
├─────────────────────────────────────────────────────────────┤
│                    命令层 (Commands)                          │
│  CommandRegistry → CommandService → CommandAction            │
├─────────────────────────────────────────────────────────────┤
│                    代理层 (Agent)                             │
│  ┌────────┐ ┌───────────┐ ┌──────────────┐ ┌─────────┐    │
│  │ Core   │ │ Context   │ │ PromptBuilder│ │SubAgent │    │
│  │ Agent  │ │ Manager   │ │              │ │ System  │    │
│  └────────┘ └───────────┘ └──────────────┘ └─────────┘    │
├─────────────────────────────────────────────────────────────┤
│                    工具层 (Tools)                             │
│  ToolRegistry → BaseTool → [各具体工具]                      │
├─────────────────────────────────────────────────────────────┤
│                    模型层 (Model)                             │
│  OpenAIClient → [Chat Completions / Responses 协议]          │
├─────────────────────────────────────────────────────────────┤
│                    基础层 (Infrastructure)                    │
│  Config / Settings / Stats / Debug / Session / Skills        │
└─────────────────────────────────────────────────────────────┘
```

---

## 2.3 核心数据流

```
用户输入 → CommandService.execute()
              ↓ (若是 slash 命令)
           CommandAction 分发
              ↓ (若是普通消息)
           Agent.process()
              ↓
           ContextManager.build_messages() → 组装 API 请求
              ↓
           OpenAIClient.stream() → 流式获取 LLM 响应
              ↓
           解析 tool_calls → Agent._execute_tool_batch()
              ↓                        ↓
           run_tool_batch()    并行安全/串行策略
              ↓
           Tool.execute() → 各工具执行
              ↓
           结果追加到 Context → 继续循环直到无 tool_calls
              ↓
           最终文本响应返回给用户
```

---

## 2.4 核心交互序列图

```
用户             TUI界面            Agent              模型API          工具系统
 │                 │                 │                   │                 │
 │── 输入消息 ────→│                 │                   │                 │
 │                 │── process() ───→│                   │                 │
 │                 │                 │── build_messages  │                 │
 │                 │                 │── stream() ──────→│                 │
 │                 │                 │                   │                 │
 │                 │                 │←── 流式响应 ──────│                 │
 │                 │←── 流式内容 ────│                   │                 │
 │                 │ (on_stream)     │                   │                 │
 │                 │                 │── 检测 tool_calls │                 │
 │                 │                 │── execute() ────────────────────→│
 │                 │                 │                   │                 │
 │                 │←── tool 事件 ───│                   │                 │
 │                 │ (on_tool_start) │                   │                 │
 │                 │                 │                   │                 │
 │                 │                 │←── 工具结果 ────────────────│
 │                 │                 │── add_message     │                 │
 │                 │                 │    (tool result)  │                 │
 │                 │                 │── 下一轮循环 ────→│                 │
 │                 │                 │    (若返回 tool)  │                 │
 │                 │←── 最终响应 ────│                   │                 │
 │←── 展示结果 ────│                 │                   │                 │
```

---

## 2.5 功能模块分解

| 层次 | 模块 | 子模块 | 说明 |
|------|------|--------|------|
| **模型层** | `model` | `client.py` | OpenAI-compatible API 客户端，支持 Chat Completions 和 Responses 协议 |
| **代理层** | `agent` | `core.py` | 核心 Agent 编排逻辑，消息循环、工具调用 |
| | | `context.py` | 上下文管理：系统/项目/对话三层，压缩策略 |
| | | `prompt_builder.py` | 系统提示词构建器，可组合的 PromptSection |
| | | `tool_execution.py` | 工具调用聚合、参数解析、执行 |
| | | `history.py` | 会话历史序列化/反序列化 |
| | `agent.subagent` | `manager.py` | 子代理系统顶层门面 |
| | | `thread.py` | 子代理独立运行循环 |
| | | `role.py` | 内置+TOML自定义角色定义 |
| | | `lifecycle.py` | 状态转换规则 |
| | | `channel.py` | 异步消息队列 |
| | | `spawn_tree.py` | 父子关系树 |
| | | `context.py` | Fork 上下文 |
| | | `registry.py` | 线程注册表 |
| | | `watcher.py` | 完成监听器 |
| **工具层** | `tools` | `file_ops.py` | Read/ReadBatch/Write/Edit/MultiEdit/LS/Diff/Revert/PatchApply/Format |
| | | `shell.py` | Bash 执行（前台/后台） |
| | | `search.py` | Glob/Grep/RepoMap |
| | | `web.py` | WebFetch/WebSearch |
| | | `todo.py` | TodoWrite 任务跟踪 |
| | | `verify.py` | Verify 测试执行 |
| | | `monitor.py` | 后台任务监控 |
| | | `agent_tool.py` | 子代理启动工具 |
| | | `plan_mode.py` | 模式切换工具 |
| | | `question.py` | 用户提问工具 |
| | | `skills.py` | 技能激活工具 |
| **命令层** | `commands` | `base.py` | CommandSpec + BaseCommand |
| | | `registry.py` | 命令注册表 |
| | | `service.py` | 命令执行服务 |
| | | `builtin.py` | 30+ 内置斜杠命令 |
| | | `dynamic.py` | Markdown 动态命令 |
| | | `setup.py` | 注册表构建 |
| **配置层** | `config` | `settings.py` | Pydantic 配置模型 |
| | | `paths.py` | 路径管理 |
| | | `ssl_config.py` | SSL/TLS 环境变量配置 |
| **UI 层** | `tui` | `app.py` | Textual App 主应用 |
| | | `screens/` | 各个屏幕组件 |
| | | `widgets/` | UI 小部件 |
| | `repl` | `repl.py` | 终端 REPL 模式 |
| | `headless` | `headless.py` | 非交互式模式 |
| **技能层** | `skills` | `base.py` | 技能基类和配置 |
| | | `loader.py` | 多路径技能加载器 |
| **支撑层** | 根模块 | `bootstrap.py` | 运行时组件装配 |
| | | `collaboration.py` | 协作模式定义 |
| | | `stats.py` | 统计收集 |
| | | `debug.py` | 调试日志 (Singleton) |
| | | `input_history.py` | 持久化输入历史 |
| | | `project_context.py` | 项目上下文加载 |
| | | `utils/truncation.py` | Token 预算截断 |
| | | `utils/clipboard.py` | 剪贴板工具 |
| | | `eval/runner.py` | Eval 运行器 |

---

*上一章：[01-overview.md](01-overview.md) — 需求概述*
*下一章：[03-model-layer.md](03-model-layer.md) — 模型层*
