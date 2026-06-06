# CodeFlow

一个基于 Python 和 Textual 的终端用户界面（TUI）代码代理工具。

## 功能特性

- **OpenAI 兼容 API** - 支持多端点管理，兼容 Chat Completions 与 Responses 协议
- **工具调用** - 文件读写、搜索、Shell、后台任务、验证、diff/patch/revert、轻量格式化
- **Harness 运行策略** - 只读工具同轮并发，文件修改和进程工具按模型顺序串行，并统一受超时保护
- **验证与 Eval** - 自动发现常见测试命令，记录最后一次验证状态，并支持 JSON/JSONL 任务评测
- **Slash 命令体验** - 元数据驱动的命令帮助、别名、参数补全、动态 Markdown 命令和 Skill 直达命令
- **Skill 插件系统** - YAML 驱动的可扩展技能，可通过 `/skill <name>` 或 `/<skill-name>` 调用
- **SubAgent 并行执行** - 多任务并行处理
- **会话历史持久化** - 自动保存对话记录
- **可操作 TUI** - 语法高亮预览、可展开工具结果、验证状态、文件变更状态和活动侧栏

## 快速开始

### 环境要求

- Python >= 3.11
- Linux / macOS / Windows (WSL)

### 安装

```bash
# 克隆仓库
git clone <repo-url>
cd codeflow

# 安装依赖
pip install -e . --break-system-packages
```

### 配置

创建配置文件 `~/.codeflow/config.yaml`：

```yaml
model:
  current_endpoint: openai
  current_model: openai/gpt-4o
  endpoints:
    - id: openai
      name: OpenAI
      base_url: https://api.openai.com/v1
      api_key: ${OPENAI_API_KEY}
      protocol: responses   # chat 或 responses
      default_model: gpt-4o
      enabled: true

agent:
  max_context_tokens: 100000

tools:
  security_level: simple
  allow_workspace_escape: false
  default_timeout_ms: 300000
  shell:
    timeout: 30
    blocked_commands:
      - "rm -rf /"
      - "mkfs"
```

> **提示**: TUI 中可用 `/auth` 或 `/endpoints` 打开端点管理弹窗；`base_url` 支持带或不带 `/v1` 后缀。

### 运行

```bash
python3 -m codeflow
```

## 使用指南

### 界面布局

```
┌─────────────────────────────────────────────────────────────┐
│  CodeFlow v0.1.0 │ Model: gpt-4o │ Context: 12k/100k       │
├─────────────────────────────────┬───────────────────────────┤
│                                 │                           │
│         对话面板                │       Agent Sidebar       │
│         (Chat Panel)            │       Overview            │
│                                 │                           │
│                                 ├───────────────────────────┤
│                                 │                           │
│                                 │       Files / Activity    │
│                                 │       Skills              │
│                                 │                           │
├─────────────────────────────────┴───────────────────────────┤
│  > 输入消息...                                              │
└─────────────────────────────────────────────────────────────┘
```

右侧 Agent Sidebar 在宽屏下显示，包含 `Overview` / `Files` / `Activity` / `Skills` 标签页：默认展示上下文占用、模型、模式、验证状态和会话健康；`Files` 保留文件预览和变更状态，大文件预览只渲染前 2000 行以保持界面流畅；`Activity` 汇总工具目标、结果首行和 API 使用；`Skills` 展示当前加载的技能。

底部输入托盘支持普通消息、Slash 命令和 Shell 命令三种输入通道；Slash 命令补全会显示分类、参数提示和来源，并在参数位置补全模型、Skills、会话、后台任务和文件路径。

### 快捷键

底部输入框会在启动和常规操作后保持聚焦，因此普通字母会优先作为输入内容。应用级操作优先使用 Slash 命令：

| 操作 | 方式 |
|--------|------|
| 查看状态 | `/status` |
| 选择模型 | `/model`、`/models` |
| 管理模型端点 | `/auth`、`/endpoints` |
| 查看 Skills | `/skills` |
| 进入规划 | `/plan [prompt]` |
| 审查代码 | `/review [target]` |
| 加载文件上下文 | `/mention <file|dir>...` |
| 运行验证 | `/verify [command]` |
| 查看变更 | `/diff [absolute-file-path]` |
| 格式化文件 | `/format <absolute-file-path>` |
| 回退会话内变更 | `/revert <absolute-file-path>` |
| 运行 Eval | `/eval <tasks.jsonl|tasks.json> [--report report.md]` |
| 管理后台任务 | `/monitor list|read|stop ...`、`/ps`、`/stop <task_id>` |
| 新建/恢复会话 | `/new`、`/resume [session_id]` |
| 导出会话 | `/export [path.md]` |
| 清空上下文 | `/clear` |
| 退出应用 | `/quit` |
| 切换协作模式 | `Shift+Tab` |
| 中断正在运行的请求 | `Esc` |

### 基本使用流程

1. **配置端点** - 输入 `/auth` 或 `/endpoints`，添加/编辑 API Key、Base URL、协议、默认模型和启用状态
2. **选择模型** - 输入 `/model` 或 `/models`，从所有启用端点聚合出的模型列表中选择要使用的模型
3. **输入消息** - 在底部输入框输入你的问题或任务
4. **查看响应** - Agent 会调用 LLM 并在对话面板显示响应
5. **工具执行** - Agent 会自动调用工具（如读取文件、执行命令）
   - 工具调用默认显示紧凑摘要；已完成工具调用可点击展开完整结果
   - `TodoWrite` 会额外显示 `Updated Plan` 树形待办卡片
   - 只读工具可同轮并发；文件修改和进程工具会按模型请求顺序串行执行

### Slash 命令

TUI、REPL 和 headless 共用同一套命令注册表和执行服务。命令支持带引号的参数、别名、未知命令建议、结构化动作，以及按分类展示的 `/help` 输出。

常用工作流命令：
- `/plan [prompt]`：进入 Plan 模式，带 prompt 时立即发起规划请求
- `/review [target]`：用只读工具审查当前变更或目标路径
- `/mention <file|dir>...`：把文件或目录直接加入上下文
- `/new` / `/resume [session_id]`：新建或恢复会话
- `/copy` / `/export [path.md]`：复制最近回复或导出当前会话
- `/compact`、`/ps`、`/stop <task_id>`：分别是 `/compress`、`/monitor list`、`/monitor stop` 的快捷别名

自定义命令可放在 `./.codeflow/commands/*.md` 或 `~/.codeflow/commands/*.md`。Markdown frontmatter 可声明 `description`、`aliases`、`category`、`argument-hint`、`allowed-tools`、`mode`、`model`、`subagent`、`allow-writes`；`subagent: true` 会把渲染后的命令放进隔离 SubAgent 执行，只把摘要结果写回父会话。默认只暴露只读工具；需要写文件或运行进程类工具时必须显式设置 `allow-writes: true`。正文支持 `$ARGUMENTS`、`$1`、`@file` 和 shell 模板。详见根目录 `docs/COMMANDS.md`。

## 配置详解

### 配置文件位置

| 类型 | 路径 |
|------|------|
| 全局配置 | `~/.codeflow/config.yaml` |
| 项目配置 | `./.codeflow/config.yaml` |
| Skills 目录 | `~/.codeflow/skills/` |
| 会话历史 | `~/.codeflow/history/` |

### 完整配置示例

```yaml
# 模型配置
model:
  current_endpoint: openai
  current_model: openai/gpt-4o         # 多端点时使用 <endpoint-id>/<model>
  endpoints:
    - id: openai
      name: OpenAI Responses
      base_url: https://api.openai.com/v1
      api_key: ${OPENAI_API_KEY}       # 支持环境变量
      protocol: responses              # responses 使用 /v1/responses
      default_model: gpt-4o
      enabled: true
      request_params:
        reasoning:
          effort: low
    - id: local
      name: Local Chat
      base_url: http://localhost:11434/v1
      api_key: ollama
      protocol: chat                   # chat 使用 /v1/chat/completions
      default_model: llama3
      enabled: false
      request_params: {}
  # 兼容旧配置的 base_url/api_key/request_params 字段仍可使用；
  # 保存配置时会和 current_endpoint 对应端点保持同步。

# Agent 配置
agent:
  max_context_tokens: 100000           # 最大上下文 Token 数
  auto_compress: true                  # 自动压缩上下文
  require_tool_confirm: false          # 工具执行前是否需要确认

# 工具配置
tools:
  security_level: simple                # simple 默认轻量防护；strict 启用读前写和 mtime 防护
  allow_workspace_escape: false         # 默认限制文件/搜索工具在当前工作区内
  default_timeout_ms: 300000           # 单个工具调用默认超时（毫秒）
  shell:
    timeout: 30                        # Shell 命令超时时间（秒）
    blocked_commands:                  # 禁止执行的命令
      - "rm -rf /"
      - "mkfs"

# SubAgent 配置
subagent:
  max_threads: 6                       # 最大并行 SubAgent 数
  max_depth: 1                         # 最大 SubAgent 嵌套深度
  default_max_turns: 50                # SubAgent 最大轮数
  default_timeout: 1800                # SubAgent 超时时间（秒，30 分钟）

# UI 配置
ui:
  theme: dark
  show_preview: true
```

### 支持的 API

CodeFlow 支持所有 OpenAI 兼容的 API。端点 `protocol` 可设为 `chat` 或 `responses`，`/models` 只列出启用端点的模型：

```yaml
model:
  current_endpoint: deepseek
  current_model: deepseek/deepseek-chat
  endpoints:
    - id: deepseek
      name: DeepSeek
      base_url: https://api.deepseek.com/v1
      api_key: sk-xxx
      protocol: chat
      default_model: deepseek-chat
      enabled: true
    - id: ollama
      name: Ollama
      base_url: http://localhost:11434/v1
      api_key: ollama
      protocol: chat
      default_model: llama3
      enabled: true
```

## Skill 插件

Skills 会从以下目录自动发现（优先级从高到低）：
- `~/.codeflow/skills/` — 用户全局技能
- `~/.agent/skills/` — Agent 系统技能
- `./.codeflow/skills/` — 项目级技能

### 创建自定义 Skill

1. 创建目录：

```bash
mkdir -p ~/.codeflow/skills/my-skill
```

2. 创建 `SKILL.md`（YAML 头信息 + Markdown 内容）：

```markdown
---
name: my-skill
description: 我的自定义技能
version: 1.0.0
trigger:
  type: keyword          # manual | keyword
  keywords:
    - "my-keyword"
allowed_tools:           # 可选：限制可用工具
  - Read
  - Bash
as_subagent: true        # 作为 SubAgent 运行
---

你是一个专业的助手。

用户请求: {input}

请根据以上请求提供帮助。
```

### 使用 Skill

Skills 会在启动时自动加载。关键词触发的 Skill 会在用户输入匹配关键词时自动激活。
已加载的 Skill 会同时出现在 `/skills`、`/skill <name> [input]` 和不冲突的 `/<skill-name> [input]` 直达命令中。

## 工具系统

### 内置工具

| 工具 | 描述 |
|------|------|
| `Read` | 读取工作区内 UTF-8 文本文件，默认按 token budget 截断；TUI 文件预览/文件上下文同步最多保留前 2000 行 |
| `Write` | 写入文件；默认可直接覆盖，`strict` 模式要求先 `Read` 并检查 mtime |
| `Edit` / `MultiEdit` | 对文件做唯一字符串替换或原子多处替换 |
| `LS` | 列出工作区内目录内容 |
| `Glob` / `Grep` | 文件匹配和内容搜索 |
| `RepoMap` | 生成 Python AST 符号索引 |
| `Bash` | 执行单次 Shell 命令，支持超时、黑名单、后台任务 |
| `Monitor` | 列出、读取或停止后台 Shell 任务 |
| `Verify` | 运行测试/检查命令，或自动发现 pytest/npm/cargo/go 常见验证命令 |
| `Diff` / `PatchApply` / `RevertOwnChanges` | 查看、应用或回退 CodeFlow 会话内变更 |
| `Format` | 对 Python 文件做内置轻量格式化 |
| `WebFetch` / `WebSearch` | 获取网页内容或搜索 Web |
| `TodoWrite` | 更新任务计划，并在 TUI 中渲染 `Updated Plan` 卡片 |

### 安全机制

- 默认采用 Pi 风格轻量安全：文件和搜索工具可用相对路径，但会限制在当前工作区内
- `tools.security_level: simple` 下，`Write` / `Edit` / `MultiEdit` 可直接修改已有文件；`Diff` / `RevertOwnChanges` 依赖会话快照作为回退安全网
- `tools.security_level: strict` 会恢复读前写/读前改要求，并检查读取后的 mtime，避免覆盖外部修改
- `tools.allow_workspace_escape: true` 可允许文件和搜索工具访问工作区外路径，默认关闭
- 统一工具执行器会应用 `tools.default_timeout_ms`
- 只读工具可并发执行；文件修改和进程工具串行执行
- Bash 支持危险命令黑名单（如 `rm -rf /`）和超时保护
- 可配置工具执行确认

## 会话管理

### 自动保存

每次对话后自动保存到 `~/.codeflow/history/`，包括：
- 对话消息
- 加载的文件上下文
- 使用的模型

### 恢复会话

会话历史可通过 SessionManager API 恢复：

```python
from codeflow.agent.history import SessionManager

manager = SessionManager()
session = manager.load_session("session-id")
manager.restore_to_context(agent.context)
```

## 开发

### 运行测试

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

### 项目结构

```
codeflow/
├── agent/      # Agent 核心（上下文、SubAgent、历史）
├── config/     # 配置管理
├── model/      # API 客户端
├── skills/     # Skill 插件系统
├── tools/      # 工具层
└── tui/        # Textual TUI 界面

tests/          # 测试文件
docs/           # 设计文档
```

### 项目基线

| 指标 | 数值 |
|------|------|
| 版本 | 0.1.0 |
| Python 版本 | >= 3.11 |
| 测试入口 | `pytest tests/ -v` |
| 主要入口 | `python3 -m codeflow` |

## 使用示例

### 示例 1：代码分析

```
用户: 分析当前目录下的 main.py 文件，找出潜在的问题

Agent 会：
1. 调用 `Read` 读取 main.py
2. 分析代码并列出问题
3. 给出改进建议
```

### 示例 2：执行命令

```
用户: 运行 pytest tests/ -v 并告诉我测试结果

Agent 会：
1. 调用 `Bash` 或 `Verify` 执行命令
2. 解析输出结果
3. 总结测试通过/失败情况
```

### 示例 3：创建文件

```
用户: 创建一个简单的 FastAPI 应用，保存为 app.py

Agent 会：
1. 编写 FastAPI 代码
2. 调用 `Write` 写入 app.py
3. 告知创建成功
```

### 示例 4：使用 Skill

```
用户: brainstorm 一个用户认证系统的设计

Agent 会：
1. 自动触发 brainstorming skill
2. 以设计模式探索需求
3. 输出设计方案
```

## 使用技巧

1. **精确描述任务** - 明确说明你想要 Agent 做什么
2. **提供上下文** - 提及相关文件名或路径
3. **分步请求** - 复杂任务可以分多步完成
4. **检查结果** - Agent 执行的操作可在预览面板查看

## 故障排除

### API Key 未设置

```
Error: No API key configured
```

解决：设置环境变量，或在 `/auth` / `/endpoints` 中给已启用端点配置 `api_key`

### 模型未选择

```
Error: No model selected
```

解决：输入 `/models` 选择模型，或在配置中设置 `current_model`

### 连接超时

```
Error: Connection timeout
```

解决：检查网络连接和 API URL 是否正确

## 许可证

MIT License
