# 输入模式设计文档

## 概述

重新设计 CodeFlow TUI 的用户输入系统，支持多种输入模式：Prompt（默认）、Command（`/` 前缀）、Shell（`!` 前缀），提供类似 OpenCode/Aider 的智能前缀识别体验。

## 设计目标

1. **零学习成本**：与主流 AI TUI 工具（OpenCode、Aider）一致的行为
2. **动态前缀提示**：输入框前显示当前模式的动态前缀
3. **ESC 重置**：按 ESC 清空输入并返回默认 prompt 模式
4. **Enter 提交**：Enter 键直接提交，简洁高效

## 输入模式

### Prompt 模式（默认）

- **触发条件**：空输入或首字符不是 `/` 或 `!`
- **前缀显示**：`> `
- **行为**：输入内容发送给 AI 处理
- **示例**：`> 请帮我分析这个代码`

### Command 模式

- **触发条件**：首字符为 `/`
- **前缀显示**：`/ `
- **行为**：执行斜杠命令，支持命令补全
- **示例**：`/ help` 执行 /help 命令

### Shell 模式

- **触发条件**：首字符为 `!`
- **前缀显示**：`! `
- **行为**：执行 shell 命令，输出自动添加到对话
- **示例**：`! ls -la` 执行命令并显示结果

## 前缀显示逻辑

```python
def get_prefix(text: str) -> str:
    if text.startswith("/"):
        return "/ "
    elif text.startswith("!"):
        return "! "
    else:
        return "> "
```

## ESC 键行为

- 清空当前输入内容
- 重置到默认 prompt 模式（`> ` 前缀）
- 隐藏命令补全列表（如有）

## 边界情况处理

| 场景 | 处理 |
|------|------|
| 输入 `//` | 视为命令 `/`，前缀显示 `/ `，内容为 `/` |
| 输入 `!!` | 视为 shell 命令 `!`，前缀显示 `! `，内容为 `!` |
| 删除首字符 | 自动切换回对应模式 |
| 空输入提交 | 忽略，不执行任何操作 |

## 实现计划

### 修改文件

1. **`codeflow/tui/widgets/input.py`**
   - 新增 `InputMode` 枚举
   - 新增 `current_mode` 响应式属性
   - 新增 `ShellSubmitted` 消息类型
   - 修改 `on_input_changed` 自动切换模式
   - 修改 `on_key` 处理 ESC 重置

2. **`codeflow/tui/app.py`**
   - 新增 `on_user_input_shell_submitted` 处理器
   - 执行 shell 命令并添加结果到对话

### 实现步骤

1. 在 `input.py` 中定义 `InputMode` 枚举
2. 修改 `UserInput` 类，添加模式切换逻辑
3. 实现动态前缀显示
4. 添加 `ShellSubmitted` 消息和处理逻辑
5. 在 `app.py` 中处理 shell 命令执行

## UI 效果示例

```
┌──────────────────────────────────────┐
│ > 请帮我分析这个代码                  │  ← prompt 模式
└──────────────────────────────────────┘

┌──────────────────────────────────────┐
│ / help                                │  ← 命令模式
└──────────────────────────────────────┘

┌──────────────────────────────────────┐
│ ! ls -la                              │  ← shell 模式
└──────────────────────────────────────┘
```

## 参考

- OpenCode TUI: https://opencode.ai/docs/tui/
- Aider Commands: https://aider.chat/docs/usage/commands.html
