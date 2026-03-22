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

# 创建虚拟环境
python3 -m venv .venv
source .venv/bin/activate

# 安装依赖
pip install -e .
```

### 配置

设置 API Key 环境变量：

```bash
export OPENAI_API_KEY=your-api-key
```

或创建配置文件 `~/.codeflow/config.yaml`：

```yaml
model:
  base_url: https://api.openai.com/v1
  api_key: your-api-key
  current_model: gpt-4o
```

### 运行

```bash
python -m codeflow
```

## 使用指南

### 界面布局

```
┌─────────────────────────────────────────────────────────────┐
│  CodeFlow v0.1.0 │ Model: gpt-4o │ Context: 12k/100k       │
├─────────────────────────────────┬───────────────────────────┤
│                                 │                           │
│         对话面板                │       进度面板            │
│         (Chat Panel)            │       (Progress Panel)    │
│                                 │                           │
│                                 ├───────────────────────────┤
│                                 │                           │
│                                 │       预览面板            │
│                                 │       (Preview Panel)     │
│                                 │                           │
├─────────────────────────────────┴───────────────────────────┤
│  > 输入消息...                                              │
└─────────────────────────────────────────────────────────────┘
```

### 快捷键

| 快捷键 | 功能 |
|--------|------|
| `M` | 选择模型 - 从 API 获取可用模型列表 |
| `S` | 查看 Skills - 显示已加载的技能 |
| `C` | 清空上下文 - 保存当前会话并开始新会话 |
| `Q` | 退出应用 |

### 基本使用流程

1. **选择模型** - 按 `M` 键，从列表中选择要使用的模型
2. **输入消息** - 在底部输入框输入你的问题或任务
3. **查看响应** - Agent 会调用 LLM 并在对话面板显示响应
4. **工具执行** - Agent 会自动调用工具（如读取文件、执行命令）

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
# OpenAI
model:
  base_url: https://api.openai.com/v1
  api_key: sk-xxx

# Azure OpenAI
model:
  base_url: https://your-resource.openai.azure.com/openai/deployments/your-deployment
  api_key: xxx

# 其他兼容 API（如 DeepSeek、智谱等）
model:
  base_url: https://api.deepseek.com/v1
  api_key: sk-xxx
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

2. 创建配置文件 `skill.yaml`：

```yaml
name: my-skill
description: 我的自定义技能
version: 1.0.0
trigger:
  type: keyword          # manual | keyword
  keywords:
    - "my-keyword"
prompt_file: prompt.md
allowed_tools:           # 可选：限制可用工具
  - file_read
  - shell_exec
as_subagent: true        # 作为 SubAgent 运行
max_turns: 10
timeout: 300
```

3. 创建提示词模板 `prompt.md`：

```markdown
你是一个专业的助手。

用户请求: {input}

请根据以上请求提供帮助。
```

### 使用 Skill

Skills 会在启动时自动加载。关键词触发的 Skill 会在用户输入匹配关键词时自动激活。

## 工具系统

### 内置工具

| 工具 | 描述 |
|------|------|
| `file_read` | 读取文件内容 |
| `file_write` | 写入文件内容 |
| `list_directory` | 列出目录内容 |
| `shell_exec` | 执行 Shell 命令 |

### 安全机制

- 危险命令黑名单（如 `rm -rf /`）
- 命令执行超时保护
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
```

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

解决：按 `M` 键选择模型，或在配置中设置 `current_model`

### 连接超时

```
Error: Connection timeout
```

解决：检查网络连接和 API URL 是否正确

## 许可证

MIT License
