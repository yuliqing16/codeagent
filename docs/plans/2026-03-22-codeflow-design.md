# CodeFlow - Python TUI Code Agent 设计文档

## 概述

CodeFlow 是一个基于 Python + Textual 的终端 Code Agent 工具，参考 OpenAI Codex CLI 实现。支持 OpenAI 兼容 API，具备工具调用、Skill 插件系统、上下文管理、SubAgent 并行调度等功能。

## 技术选型

| 组件 | 选择 | 理由 |
|------|------|------|
| TUI 框架 | Textual | 现代异步框架，组件丰富，CSS 样式支持 |
| HTTP 客户端 | httpx | 异步支持，性能优秀 |
| 配置格式 | YAML | 人类可读，支持注释 |
| 数据验证 | Pydantic | 类型安全，自动校验 |
| Python 版本 | 3.11+ | asyncio.TaskGroup 等现代特性 |

## 架构设计

采用分层单体架构：

```
┌─────────────────────────────────────────────┐
│              TUI Layer (Textual)            │
├─────────────────────────────────────────────┤
│              Agent Core (异步)              │
├─────────────────────────────────────────────┤
│              Tool Layer                     │
├─────────────────────────────────────────────┤
│              Model Layer                    │
└─────────────────────────────────────────────┘
```

## 项目结构

```
codeflow/
├── pyproject.toml
├── codeflow/
│   ├── __init__.py
│   ├── __main__.py
│   ├── tui/
│   │   ├── app.py
│   │   ├── widgets/
│   │   │   ├── chat.py
│   │   │   ├── progress.py
│   │   │   ├── preview.py
│   │   │   └── control.py
│   │   └── screens/
│   │       ├── main.py
│   │       └── model_select.py
│   ├── agent/
│   │   ├── core.py
│   │   ├── context.py
│   │   ├── subagent.py
│   │   └── task.py
│   ├── tools/
│   │   ├── base.py
│   │   ├── file_ops.py
│   │   ├── shell.py
│   │   ├── web.py
│   │   └── registry.py
│   ├── skills/
│   │   ├── loader.py
│   │   ├── base.py
│   │   └── builtin/
│   ├── model/
│   │   ├── client.py
│   │   └── stream.py
│   └── config/
│       ├── settings.py
│       └── paths.py
└── skills/
```

## 核心模块设计

### 1. TUI 层

#### 界面布局

```
┌─────────────────────────────────────────────────────────────────────┐
│  Header: CodeFlow | Model | Context | Tasks                         │
├───────────────────────────────────┬─────────────────────────────────┤
│         对话面板 (Chat)           │         进度面板 (Progress)     │
├───────────────────────────────────┴─────────────────────────────────┤
│         预览面板 (Preview)                                          │
├─────────────────────────────────────────────────────────────────────┤
│  Footer: [M]模型 [S]Skills [C]清空 [/]命令 [Q]退出                  │
├─────────────────────────────────────────────────────────────────────┤
│  Input: > 输入消息...                                               │
└─────────────────────────────────────────────────────────────────────┘
```

#### 快捷键

| 键 | 功能 |
|----|------|
| M | 打开模型选择 |
| S | Skill 管理面板 |
| C | 清空上下文 |
| / | 命令模式 |
| Tab | 切换焦点 |
| Ctrl+C | 中断任务 |

### 2. Agent 核心

#### 主循环

```python
class Agent:
    async def run(self, user_input: str):
        self.context.add_message("user", user_input)
        
        while True:
            messages = self.context.build_messages()
            async for chunk in self.model.stream(messages, tools=self.tools):
                if chunk.content:
                    self.tui.emit("stream", chunk.content)
                if chunk.tool_call:
                    result = await self.execute_tool(chunk.tool_call)
                    self.context.add_message("tool", result)
                    break
            else:
                break
```

### 3. 工具系统

#### 基类

```python
class BaseTool(ABC):
    name: str
    description: str
    parameters: dict  # JSON Schema
    
    @abstractmethod
    async def execute(self, **kwargs) -> str: ...
```

#### 内置工具

- `file_read`: 读取文件
- `file_write`: 写入文件
- `file_edit`: 编辑文件
- `shell_exec`: 执行 Shell 命令
- `web_fetch`: HTTP 请求

#### Shell 安全策略

- 黑名单阻止危险命令
- 可选用户确认
- 超时限制

### 4. 上下文管理

```python
class ContextManager:
    messages: list[Message]
    files: dict[str, FileContext]
    max_tokens: int
    
    def add_message(role, content): ...
    def add_file(path, content): ...
    def _maybe_compress(): ...  # 超阈值时自动摘要压缩
```

### 5. 模型层

#### OpenAI 兼容客户端

```python
class OpenAIClient:
    async def list_models(self) -> list[ModelInfo]:
        # GET /v1/models
    
    async def stream(self, messages, tools):
        # POST /v1/chat/completions (streaming)
```

**原则**：不预设模型能力，完全依赖 API 返回。

### 6. Skill 插件系统

#### 目录结构

```
~/.codeflow/skills/          # 全局
./.codeflow/skills/          # 项目级
```

#### 配置格式 (skill.yaml)

```yaml
name: code-review
description: 代码审查
trigger:
  type: manual
prompt_file: prompt.md
allowed_tools: [file_read, shell_exec]
as_subagent: true
```

### 7. SubAgent 系统

```python
class SubAgentManager:
    async def spawn(task_id, config): ...
    async def run_parallel(tasks): ...  # 并行执行
```

### 8. 配置管理

#### 存储位置

```
~/.codeflow/config.yaml      # 全局
./.codeflow/config.yaml      # 项目级覆盖
```

#### 配置示例

```yaml
model:
  base_url: "https://api.openai.com/v1"
  api_key: "${OPENAI_API_KEY}"
  current_model: "gpt-4o"

agent:
  max_context_tokens: 100000
  auto_compress: true

tools:
  shell:
    timeout: 30
    blocked_commands: ["rm -rf /"]
```

## 依赖

```toml
[project]
dependencies = [
    "textual>=0.50.0",
    "httpx>=0.27.0",
    "pyyaml>=6.0",
    "rich>=13.0",
    "pydantic>=2.0",
    "tiktoken>=0.5.0",
]
```

## 实现优先级

### P0 - 核心功能
- Model Client (API 调用 + 模型列表)
- Agent Core (主循环 + 工具调用)
- TUI 基础框架 (对话面板)

### P1 - 重要功能
- 上下文管理 (自动压缩)
- 完整工具集 (文件/Shell/网络)
- 进度面板

### P2 - 增强功能
- Skill 插件系统
- SubAgent 并行调度
- 预览面板
- 会话历史持久化
