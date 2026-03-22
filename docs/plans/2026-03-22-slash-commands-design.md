# Slash Commands System Design

## Overview

为 CodeFlow CLI 添加斜杠命令系统，支持类似 iFlow CLI 的命令行交互体验。

## Requirements

- 支持 `/` 开头的命令解析和执行
- `/model` - 选择模型（自动获取列表优先，失败回退手工输入）
- `/auth` - 逐步引导设置 api_key, base_url, model
- 配置持久化到 `~/.codeflow/config.yaml`
- 支持子命令结构（如 `/chat list`）

## Architecture

### Module Structure

```
codeflow/
└── commands/
    ├── __init__.py      # 导出 CommandRegistry
    ├── base.py          # BaseCommand 基类
    ├── registry.py      # 命令注册表
    └── builtin.py       # 内置命令实现
```

### Core Classes

```python
# base.py
@dataclass
class CommandContext:
    app: "CodeFlowApp"
    args: list[str]
    raw_input: str

@dataclass  
class CommandResult:
    success: bool
    message: str = ""
    require_input: bool = False
    prompt: str = ""

class BaseCommand(ABC):
    name: str
    description: str
    
    @abstractmethod
    async def execute(self, ctx: CommandContext) -> CommandResult:
        pass
```

### Data Flow

```
用户输入 "/model gpt-4"
       ↓
UserInput.on_input_submitted()
       ↓
检测 "/" 开头 → CommandParser.parse()
       ↓
CommandRegistry.get("model")
       ↓
ModelCommand.execute(ctx)
       ↓
返回 CommandResult
       ↓
ChatWidget 显示结果
```

## Commands

| 命令 | 子命令 | 功能 |
|------|--------|------|
| `/auth` | - | 逐步引导设置 api_key, base_url, model |
| `/model` | - | 选择模型 |
| `/clear` | - | 清空上下文 |
| `/help` | - | 显示帮助 |
| `/about` | - | 显示系统信息 |
| `/chat` | `save`, `list`, `resume`, `delete` | 会话管理 |
| `/compress` | - | 压缩上下文 |
| `/tools` | - | 列出可用工具 |
| `/skills` | - | 列出可用 skills |
| `/export` | - | 导出对话 |
| `/quit` | - | 退出 |

## `/auth` Command Flow

```
用户: /auth
系统: 请输入 API Key (当前: sk-***abc):
用户: sk-new123
系统: 请输入 Base URL (当前: https://api.openai.com/v1):
用户: https://api.custom.com/v1
系统: 正在获取可用模型...
系统: 请选择模型 [1/2/3/手工输入]:
      1. gpt-4
      2. gpt-3.5-turbo
      3. gpt-4-turbo
用户: 1
系统: 配置已保存
```

## `/model` Command Flow

```
用户: /model
系统: 正在获取模型列表...
系统: 请选择模型:
      1. gpt-4
      2. gpt-3.5-turbo
      3. 手工输入
用户: 1
系统: 已切换到 gpt-4
```

如果 API 获取失败:
```
用户: /model
系统: 无法获取模型列表，请手工输入模型 ID:
用户: claude-3-opus
系统: 已切换到 claude-3-opus
```

## Configuration Persistence

使用现有 `codeflow/config/settings.py` 机制：
- 配置文件: `~/.codeflow/config.yaml`
- `/auth` 和 `/model` 修改后调用 `save_settings()` 持久化

## Files to Modify

| 文件 | 修改内容 |
|------|----------|
| `codeflow/commands/__init__.py` | 新建，导出公共 API |
| `codeflow/commands/base.py` | 新建，定义基类 |
| `codeflow/commands/registry.py` | 新建，命令注册表 |
| `codeflow/commands/builtin.py` | 新建，内置命令实现 |
| `codeflow/tui/widgets/input.py` | 修改，添加命令检测逻辑 |
| `codeflow/tui/app.py` | 修改，集成命令系统 |
| `codeflow/model/client.py` | 修改，添加获取模型列表方法 |
| `codeflow/config/settings.py` | 修改，添加 save_settings 函数 |

## Error Handling

- 命令不存在: 显示帮助信息
- 参数错误: 显示命令用法
- API 错误: 显示错误信息，提供手工输入选项
- 配置保存失败: 显示错误，不阻塞用户

## Testing

- 单元测试: `tests/commands/test_registry.py`, `tests/commands/test_builtin.py`
- 集成测试: 在 TUI 中测试命令执行
