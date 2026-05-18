# Input Mode Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 实现智能前缀识别的输入模式系统，支持 Prompt（默认）、Command（`/`）、Shell（`!`）三种模式

**Architecture:** 在 `UserInput` 组件中添加 `InputMode` 枚举和模式切换逻辑，通过监听输入内容的首字符自动切换模式，ESC 键重置到默认模式。Shell 命令复用现有 `ShellExecTool` 执行。

**Tech Stack:** Python, Textual TUI framework

---

### Task 1: 定义 InputMode 枚举和消息类型

**Files:**
- Modify: `codeflow/tui/widgets/input.py:1-30`

**Step 1: 添加 InputMode 枚举和 ShellSubmitted 消息**

在 `input.py` 文件顶部的 import 之后添加：

```python
from enum import Enum


class InputMode(Enum):
    """Input mode types"""
    PROMPT = "prompt"    # Default: send to AI
    COMMAND = "command"  # Slash command
    SHELL = "shell"      # Shell command
```

在 `UserInput` 类的消息定义中添加（在 `CompletionCancel` 之后）：

```python
    class ShellSubmitted(Message):
        """Posted when user submits a shell command"""
        def __init__(self, command: str):
            super().__init__()
            self.command = command
```

**Step 2: 运行测试验证导入正确**

Run: `python3 -c "from codeflow.tui.widgets.input import InputMode, UserInput; print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add codeflow/tui/widgets/input.py
git commit -m "feat(input): add InputMode enum and ShellSubmitted message"
```

---

### Task 2: 实现模式切换逻辑

**Files:**
- Modify: `codeflow/tui/widgets/input.py`

**Step 1: 添加 current_mode 响应式属性**

在 `UserInput` 类中添加：

```python
    current_mode: InputMode = reactive(InputMode.PROMPT)
    
    def _get_mode_from_text(self, text: str) -> InputMode:
        """Determine input mode from text content"""
        if text.startswith("/"):
            return InputMode.COMMAND
        elif text.startswith("!"):
            return InputMode.SHELL
        else:
            return InputMode.PROMPT
    
    def get_prefix(self) -> str:
        """Get the prefix to display based on current mode"""
        if self.current_mode == InputMode.COMMAND:
            return "/ "
        elif self.current_mode == InputMode.SHELL:
            return "! "
        else:
            return "> "
```

**Step 2: 修改 on_input_changed 方法**

修改现有的 `on_input_changed` 方法：

```python
    def on_input_changed(self, event: Input.Changed):
        """Handle input changes for real-time completion and mode switching"""
        text = self.value
        cursor = self.cursor_position
        
        # Update mode based on first character
        self.current_mode = self._get_mode_from_text(text)
        
        # Check if we're typing a command
        if self.current_mode == InputMode.COMMAND:
            # Find the command part (before space)
            before_cursor = text[:cursor]
            if " " not in before_cursor:
                # Still typing command name - request completion
                self.post_message(self.CompletionRequested(text, cursor))
            else:
                # Command complete, typing args - hide completer
                self.post_message(self.CompletionCancel())
        else:
            # Not a command - hide completer
            self.post_message(self.CompletionCancel())
```

**Step 3: 运行测试**

Run: `python3 -c "from codeflow.tui.widgets.input import UserInput, InputMode; u = UserInput(); print(u.get_prefix()); print('OK')"`
Expected: `> ` then `OK`

**Step 4: Commit**

```bash
git add codeflow/tui/widgets/input.py
git commit -m "feat(input): add mode switching logic based on input prefix"
```

---

### Task 3: 修改输入提交逻辑

**Files:**
- Modify: `codeflow/tui/widgets/input.py`

**Step 1: 修改 on_input_submitted 方法**

修改现有的 `on_input_submitted` 方法：

```python
    def on_input_submitted(self, event: Input.Submitted):
        """Handle Input.Submitted message from parent class"""
        if self.value.strip():
            if self.current_mode == InputMode.SHELL:
                # Shell command: remove ! prefix and submit
                command = self.value.strip()[1:].strip()  # Remove ! and extra spaces
                self.post_message(self.ShellSubmitted(command))
            elif self.current_mode == InputMode.COMMAND:
                self.post_message(self.CommandSubmitted(self.value))
            else:
                self.post_message(self.MessageSubmitted(self.value))
            self.value = ""
            self.current_mode = InputMode.PROMPT  # Reset mode after submit
```

**Step 2: 运行测试**

Run: `python3 -c "from codeflow.tui.widgets.input import UserInput, InputMode; print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add codeflow/tui/widgets/input.py
git commit -m "feat(input): route submission based on input mode"
```

---

### Task 4: 实现 ESC 键重置

**Files:**
- Modify: `codeflow/tui/widgets/input.py`

**Step 1: 修改 on_key 方法**

修改现有的 `on_key` 方法：

```python
    def on_key(self, event):
        """Handle key events for completion navigation and mode reset"""
        key = event.key
        
        # ESC: clear input and reset to prompt mode
        if key == "escape":
            self.value = ""
            self.current_mode = InputMode.PROMPT
            self.post_message(self.CompletionCancel())
            return False  # Don't prevent default, let parent handle too
        
        # Navigation keys when completer might be active
        if key == "up":
            self.post_message(self.CompletionNavigate("up"))
            event.prevent_default()
            return True
        elif key == "down":
            self.post_message(self.CompletionNavigate("down"))
            event.prevent_default()
            return True
        elif key == "tab":
            # Tab to complete
            self.post_message(self.CompletionSelect())
            event.prevent_default()
            return True
        
        return False
```

**Step 2: 运行测试**

Run: `python3 -c "from codeflow.tui.widgets.input import UserInput, InputMode; print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add codeflow/tui/widgets/input.py
git commit -m "feat(input): ESC clears input and resets to prompt mode"
```

---

### Task 5: 实现动态前缀显示

**Files:**
- Modify: `codeflow/tui/widgets/input.py`

**Step 1: 修改 UserInput 的 CSS 和 placeholder**

在 `UserInput` 类中添加 CSS 样式和方法：

```python
    DEFAULT_CSS = """
    UserInput {
        margin: 0;
    }
    
    UserInput.prompt-mode {
        border-left: thick $primary;
    }
    
    UserInput.command-mode {
        border-left: thick $accent;
    }
    
    UserInput.shell-mode {
        border-left: thick $warning;
    }
    """
    
    def _update_mode_style(self):
        """Update CSS class based on current mode"""
        self.remove_class("prompt-mode")
        self.remove_class("command-mode")
        self.remove_class("shell-mode")
        
        if self.current_mode == InputMode.COMMAND:
            self.add_class("command-mode")
        elif self.current_mode == InputMode.SHELL:
            self.add_class("shell-mode")
        else:
            self.add_class("prompt-mode")
```

**Step 2: 在 on_input_changed 中调用样式更新**

在 `on_input_changed` 方法末尾添加：

```python
        # Update visual style
        self._update_mode_style()
```

**Step 3: 在 compose 或 __init__ 中初始化样式**

由于 UserInput 继承自 Input，需要在初始化时设置默认样式。修改类定义：

```python
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.add_class("prompt-mode")
```

**Step 4: 运行测试**

Run: `python3 -c "from codeflow.tui.widgets.input import UserInput; print('OK')"`
Expected: `OK`

**Step 5: Commit**

```bash
git add codeflow/tui/widgets/input.py
git commit -m "feat(input): add dynamic visual prefix based on mode"
```

---

### Task 6: 在 App 中处理 Shell 命令

**Files:**
- Modify: `codeflow/tui/app.py`

**Step 1: 添加 shell 命令处理器**

在 `CodeFlowApp` 类中添加（在 `on_user_input_command_submitted` 之后）：

```python
    async def on_user_input_shell_submitted(self, event: UserInput.ShellSubmitted):
        """Handle shell command submission"""
        chat = self.query_one("#chat-panel", ChatWidget)
        command = event.command
        
        if not command:
            return
        
        # Show the command in chat
        chat.add_message("user", f"!{command}")
        
        # Execute the shell command
        try:
            shell_tool = self.tools.get("shell_exec")
            if shell_tool:
                result = await shell_tool.execute(command)
                chat.add_message("system", f"$ {command}\n{result}")
            else:
                chat.add_message("system", "Error: Shell tool not available")
        except Exception as e:
            chat.add_message("system", f"Error executing command: {str(e)}")
```

**Step 2: 添加导入**

确保 `UserInput` 的导入包含 `ShellSubmitted`：

```python
from codeflow.tui.widgets.input import UserInput, CommandCompleter, InputContainer, InputMode
```

**Step 3: 运行应用验证**

Run: `python3 -c "from codeflow.tui.app import CodeFlowApp; print('OK')"`
Expected: `OK`

**Step 4: Commit**

```bash
git add codeflow/tui/app.py
git commit -m "feat(app): handle shell command execution from input"
```

---

### Task 7: 编写单元测试

**Files:**
- Create: `tests/tui/test_input_mode.py`

**Step 1: 编写测试用例**

```python
"""Tests for input mode functionality"""

import pytest
from codeflow.tui.widgets.input import UserInput, InputMode


class TestInputMode:
    """Test input mode detection"""
    
    def test_default_mode_is_prompt(self):
        """Default mode should be PROMPT"""
        assert UserInput().current_mode == InputMode.PROMPT
    
    def test_slash_prefix_triggers_command_mode(self):
        """Text starting with / should be COMMAND mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("/help")
        assert mode == InputMode.COMMAND
    
    def test_exclamation_prefix_triggers_shell_mode(self):
        """Text starting with ! should be SHELL mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("!ls")
        assert mode == InputMode.SHELL
    
    def test_plain_text_is_prompt_mode(self):
        """Plain text should be PROMPT mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("hello world")
        assert mode == InputMode.PROMPT
    
    def test_empty_text_is_prompt_mode(self):
        """Empty text should be PROMPT mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("")
        assert mode == InputMode.PROMPT
    
    def test_get_prefix_for_prompt(self):
        """Prompt mode prefix should be '> '"""
        widget = UserInput()
        widget.current_mode = InputMode.PROMPT
        assert widget.get_prefix() == "> "
    
    def test_get_prefix_for_command(self):
        """Command mode prefix should be '/ '"""
        widget = UserInput()
        widget.current_mode = InputMode.COMMAND
        assert widget.get_prefix() == "/ "
    
    def test_get_prefix_for_shell(self):
        """Shell mode prefix should be '! '"""
        widget = UserInput()
        widget.current_mode = InputMode.SHELL
        assert widget.get_prefix() == "! "
```

**Step 2: 运行测试**

Run: `pytest tests/tui/test_input_mode.py -v`
Expected: All tests PASS

**Step 3: Commit**

```bash
git add tests/tui/test_input_mode.py
git commit -m "test: add input mode unit tests"
```

---

### Task 8: 集成测试和验证

**Files:**
- Modify: None (testing only)

**Step 1: 运行全部测试**

Run: `pytest tests/ -v`
Expected: All tests PASS

**Step 2: 启动 TUI 验证**

Run: `python3 -m codeflow`
Manual test:
1. 输入普通文本 → 应显示 `> ` 风格
2. 输入 `/help` → 应显示 `/ ` 风格，触发命令补全
3. 输入 `!ls` → 应显示 `! ` 风格
4. 按 ESC → 应清空输入并重置

**Step 3: 最终提交**

```bash
git add -A
git commit -m "feat: complete input mode implementation"
```

---

## Summary

- **Tasks:** 8
- **Files modified:** 2 (`input.py`, `app.py`)
- **Files created:** 1 (`test_input_mode.py`)
- **Key features:**
  - InputMode enum with PROMPT, COMMAND, SHELL
  - Auto mode detection from input prefix
  - Dynamic visual prefix indication
  - ESC to reset
  - Shell command execution
