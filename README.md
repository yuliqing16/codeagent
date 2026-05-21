# CodeFlow

一个基于 Python 和 Textual 的终端用户界面（TUI）代码代理工具。

## 功能特性

- **OpenAI 兼容 API** - 支持任意 OpenAI 风格的 API 接口
- **工具调用** - 文件读写、Shell 命令执行
- **Skill 插件系统** - YAML 驱动的可扩展技能
- **SubAgent 并行执行** - 多任务并行处理
- **会话历史持久化** - 自动保存对话记录
- **语法高亮预览** - 支持 20+ 种编程语言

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
  base_url: https://api.openai.com/v1  # 或任意 OpenAI 兼容 API
  api_key: your-api-key
  current_model: gpt-4o

agent:
  max_context_tokens: 100000

tools:
  shell:
    timeout: 30
    blocked_commands:
      - "rm -rf /"
      - "mkfs"
```

> **提示**: `base_url` 支持带或不带 `/v1` 后缀，两种格式均可正常工作。

### 运行

```bash
# TUI 交互模式
python3 -m codeflow

# Headless 模式（终端直接调用）
python3 -m codeflow -m "总结当前项目"
python3 -m codeflow -d -m "分析代码结构"  # 带调试日志
```

## 使用指南

### 界面布局

```
┌──────────────────────────────────────────────────────────────┐
│  轻量 Header / Model / Session                               │
├───────────────────────────────────────┬──────────────────────┤
│                                       │                      │
│  聊天主舞台                           │  Agent Sidebar       │
│  - 用户消息                           │  - Overview          │
│  - Assistant 回复                     │  - Files / Activity  │
│  - 工具事件行                         │  - Skills            │
│                                       │                      │
├───────────────────────────────────────┴──────────────────────┤
│  Status + Command Completer + Bottom Input Tray             │
└──────────────────────────────────────────────────────────────┘
```

**响应式布局**：界面会根据终端宽度自动调整：
- 宽屏模式（≥80列）：聊天主列 + 右侧 Agent Sidebar 双栏布局
- 窄屏模式（<80列）：自动隐藏右侧 Agent Sidebar，只保留聊天主列和底部输入托盘，适合手机 Termux

**视觉风格**：
- 深色低对比主题，减少传统 TUI 的粗边框感
- 聊天区为主舞台，右侧 Agent Sidebar 提供 `Overview` / `Files` / `Activity` / `Skills` 标签页
- `Overview` 显示上下文占用、模型、API key 状态、协作模式、会话和压缩健康状态
- `Files` 保留语法高亮文件预览，并列出已加载进上下文的文件
- `Activity` 展示当前运行工具、最近工具调用、API 请求数和 token 统计
- `Skills` 展示已加载 skill、触发类型、subagent 模式和允许工具数量
- 输入区改为更紧凑的底部托盘式布局，命令补全与状态条统一视觉层级
- 输入前缀使用终端式提示符：普通消息为 `>`，Slash 命令为 `/`，Shell 命令为 `!`
- 协作模式独立于输入前缀：`Build` 用于直接执行，`Plan` 用于先做规划；底部提示会同时显示当前协作模式与输入通道
- 输入框支持上下键回翻历史，普通提问、Slash 命令和 Shell 命令各自维护独立历史
- 工具调用在聊天流中默认只保留一行摘要，显示工具名、主要目标、耗时和结果规模，完整输出仍保留给上下文与会话记录；`TodoWrite` 会额外显示 `Updated Plan` 待办卡片
- `Plan` 模式下，Assistant 会把最新完整计划渲染成单独的计划卡片；若需要你在几个方案中做决策，会显示可用 `↑` / `↓` / `Enter` 操作的决策卡片，最后一个选项可切换到自定义输入

### 快捷键

底部输入框会在启动和常规操作后保持聚焦，因此普通字母会优先作为输入内容。应用级操作优先使用 Slash 命令：

| 操作 | 方式 |
|--------|------|
| 选择模型 | `/model` |
| 查看 Skills | `/skills` |
| 清空上下文 | `/clear` |
| 退出应用 | `/quit` |
| 切换协作模式 | `Shift+Tab` |
| 中断正在运行的请求 | `Esc`，已流出的 Assistant 内容会保留 |

### 基本使用流程

1. **选择模型** - 输入 `/model`，从列表中选择要使用的模型
2. **输入消息** - 在底部输入框输入你的问题或任务
   - 普通提问直接输入
   - 输入 `/` 进入命令模式
   - 输入 `!` 进入 Shell 模式
   - 按 `Shift+Tab` 在 `Build` / `Plan` 间切换；这不会改变当前的 `prompt` / `command` / `shell` 输入通道
   - 按 `↑` / `↓` 回翻当前模式的历史输入；在 Slash 命令补全展开时，方向键仍优先用于补全导航
3. **查看响应** - Agent 会调用 LLM 并在对话面板显示响应
   - 请求运行期间仍可滚动聊天区、调整终端大小；按 `Esc` 可中断当前请求
4. **工具执行** - Agent 会自动调用工具（如读取文件、执行命令）
   - 聊天区只显示紧凑摘要，例如 `✓ Read /path/file.py 12.0ms · 42 lines, 1200 chars`
   - `TodoWrite` 除紧凑摘要外，还会在聊天区显示 `Updated Plan` 树形待办卡片，方便直接查看当前任务进度

### Plan / Build 协作模式

- `Build`：默认模式。更偏向直接执行任务、调用工具、修改代码并完成验证。
- `Plan`：规划模式。保留 `prompt` / `command` / `shell` 三种输入通道，但普通聊天会切换为规划导向：
  - agent 只暴露只读/规划相关工具
  - 最新完整计划会显示为单独计划卡片
  - `TodoWrite` 更新会以 Codex 风格的 `Updated Plan` 树形列表展示，使用 `✔` / `□` 标记完成和未完成步骤
  - 如果需要你在几个实现方向里做选择，会显示决策卡片；可用 `↑` / `↓` / `Enter` 选择，选中最后一个“其他...”后可直接输入自定义答案

## Headless 模式

无需进入 TUI 界面，直接在终端执行任务：

```bash
# 基本用法
python3 -m codeflow -m "你的消息"

# 示例
python3 -m codeflow -m "读取 README.md 并总结"
python3 -m codeflow -m "分析当前项目结构"
python3 -m codeflow -m "运行 pytest 并报告结果"

# 调试模式（输出到 debug.txt）
python3 -m codeflow -d -m "你的消息"
```

交互式无 TUI REPL：

```bash
python3 -m codeflow -t
```

- `TUI`、`REPL` 和 `headless` 启动时会按项目路径加载适用的 `AGENTS.md`；文件、搜索和 shell 工具访问子目录时会补充加载更深层规则
- `Build` / `Plan` 协作模式可由 TUI 快捷键或模型工具切换；TUI 会同步更新模式提示
- `AskUserQuestion` 在 TUI 中显示决策卡片，在 REPL 中提示输入；headless 模式会报告当前无法交互回答

**输出格式：**
```
◆ User: 读取 README.md 并总结

▸ Tool Call: file_read
  Args: {"absolute_path": "/path/to/README.md"}
  ID: call_xxx

  ✓ Done (5ms)
  Result:
  # README content...

这是 README 的总结...
```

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
  base_url: https://api.openai.com/v1  # API 基础 URL
  api_key: ${OPENAI_API_KEY}           # 支持环境变量
  current_model: gpt-4o                # 当前使用的模型

# Agent 配置
agent:
  max_context_tokens: 100000           # 最大上下文 Token 数
  auto_compress: true                  # 自动压缩上下文
  require_tool_confirm: false          # 工具执行前是否需要确认

# 工具配置
tools:
  shell:
    timeout: 30                        # Shell 命令超时时间（秒）
    blocked_commands:                  # 禁止执行的命令
      - "rm -rf /"
      - "mkfs"

# SubAgent 配置
subagent:
  max_concurrent: 3                    # 最大并行 SubAgent 数
  default_timeout: 300                 # 默认超时时间（秒）

# UI 配置
ui:
  theme: dark
  show_preview: true
```

### 支持的 API

CodeFlow 支持所有 OpenAI 兼容的 API：

```yaml
# OpenAI 官方
model:
  base_url: https://api.openai.com/v1
  api_key: sk-xxx
  current_model: gpt-4o

# ChatAnywhere（国内代理）
model:
  base_url: https://api.chatanywhere.tech/v1
  api_key: sk-xxx
  current_model: gpt-4o

# DeepSeek
model:
  base_url: https://api.deepseek.com/v1
  api_key: sk-xxx
  current_model: deepseek-chat

# 智谱 AI
model:
  base_url: https://open.bigmodel.cn/api/paas/v4
  api_key: xxx
  current_model: glm-4

# Ollama 本地模型
model:
  base_url: http://localhost:11434/v1
  api_key: ollama
  current_model: llama3

# Azure OpenAI
model:
  base_url: https://your-resource.openai.azure.com/openai/deployments/your-deployment
  api_key: xxx
  current_model: gpt-4
```

## Skill 插件

### 内置 Skills

| Skill | 触发方式 | 描述 |
|-------|----------|------|
| brainstorming | 关键词: "brainstorm", "design", "plan" | 探索想法，创建设计规范 |
| code-review | 手动调用 | 代码质量、安全性和最佳实践审查 |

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
  - file_read
  - shell_exec
as_subagent: true        # 作为 SubAgent 运行
max_turns: 10
timeout: 300
---

你是一个专业的助手。

用户请求: {input}

请根据以上请求提供帮助。
```

### 使用 Skill

Skills 会在启动时自动加载。关键词触发的 Skill 会在用户输入匹配关键词时自动激活。
Skills 会从以下目录自动发现（优先级从高到低）：
- `~/.codeflow/skills/` — 用户全局技能
- `~/.agent/skills/` — Agent 系统技能
- `./.codeflow/skills/` — 项目级技能

## 工具系统

### 内置工具

| 工具 | 描述 |
|------|------|
| `file_read` | 读取文件内容 |
| `file_write` | 写入文件内容 |
| `list_directory` | 列出目录内容 |
| `shell_exec` | 执行 Shell 命令 |

### 安全机制

- 文件工具要求绝对路径，并限制在当前工作区内
- 已存在文件必须先通过 `Read` 读取后才能 `Write`
- Bash 工具是单次命令执行，不是持久 shell session
- Bash 支持显式 `workdir`，并带有危险命令黑名单和超时保护
- 可配置工具执行确认

## 会话管理

### 自动保存

每次对话后自动保存到 `~/.codeflow/history/`，包括：
- 对话消息
- 加载的文件上下文
- 使用的模型
- assistant tool calls、tool message 关联关系、摘要状态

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

### 项目统计

| 指标 | 数值 |
|------|------|
| 版本 | 0.1.0 |
| Python 版本 | >= 3.11 |
| 测试数量 | 93 个 |
| 测试通过率 | 100% |
| 源文件数 | 29 个 |

## 使用示例

### 示例 1：代码分析

```
用户: 分析当前目录下的 main.py 文件，找出潜在的问题

Agent 会：
1. 调用 file_read 读取 main.py
2. 分析代码并列出问题
3. 给出改进建议
```

### 示例 2：执行命令

```
用户: 运行 pytest tests/ -v 并告诉我测试结果

Agent 会：
1. 调用 shell_exec 执行命令
2. 解析输出结果
3. 总结测试通过/失败情况
```

### 示例 3：创建文件

```
用户: 创建一个简单的 FastAPI 应用，保存为 app.py

Agent 会：
1. 编写 FastAPI 代码
2. 调用 file_write 写入 app.py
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

解决：设置环境变量或配置文件中的 `api_key`

### 模型未选择

```
Error: No model selected
```

解决：输入 `/model` 选择模型，或在配置中设置 `current_model`

### 连接超时

```
Error: Connection timeout
```

解决：检查网络连接和 API URL 是否正确

## 许可证

MIT License
