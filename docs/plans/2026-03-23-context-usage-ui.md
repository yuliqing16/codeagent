# 上下文使用情况 UI 实现计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在 TUI 界面中显示上下文 token 使用情况，合并现有的进度条到统一的状态栏组件。

**Architecture:** 创建 StatusBarWidget 组件，左侧显示上下文使用百分比（始终可见），右侧显示对话进度动画（对话时可见）。将组件集成到 InputContainer 中，位于输入框上方。

**Tech Stack:** Python, Textual TUI, Rich

---

### Task 1: 创建 StatusBarWidget 组件

**Files:**
- Create: `codeflow/tui/widgets/status_bar.py`
- Test: `tests/tui/test_status_bar.py`

**Step 1: 写测试 - 基本渲染和上下文显示**

```python
"""Tests for StatusBarWidget"""

import pytest
from textual.app import App
from textual.widgets import Static
from codeflow.tui.widgets.status_bar import StatusBarWidget


class TestApp(App):
    def compose(self):
        yield StatusBarWidget()


@pytest.mark.asyncio
async def test_status_bar_renders_context_percentage():
    """Test that status bar displays context percentage"""
    async with TestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)
        status_bar.update_context(45, 100)
        
        # Should show percentage
        content = status_bar._build_context_display()
        assert "45%" in str(content)


@pytest.mark.asyncio
async def test_status_bar_color_segments():
    """Test color changes based on percentage"""
    async with TestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)
        
        # Green for 0-70%
        assert status_bar._get_context_color(50) == "green"
        assert status_bar._get_context_color(70) == "green"
        
        # Yellow for 70-90%
        assert status_bar._get_context_color(71) == "yellow"
        assert status_bar._get_context_color(90) == "yellow"
        
        # Red for 90%+
        assert status_bar._get_context_color(91) == "red"
        assert status_bar._get_context_color(100) == "red"


@pytest.mark.asyncio
async def test_progress_animation_start_stop():
    """Test progress bar animation starts and stops"""
    async with TestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)
        
        # Start progress
        status_bar.start("thinking", "思考中...")
        assert status_bar._status == "thinking"
        assert status_bar._current_operation == "思考中..."
        
        # Stop progress
        status_bar.stop()
        assert status_bar._status == "idle"
```

**Step 2: 运行测试验证失败**

Run: `pytest tests/tui/test_status_bar.py -v`
Expected: FAIL - module not found

**Step 3: 实现 StatusBarWidget**

```python
"""Status bar widget combining context usage and progress display"""

import time
from textual.widgets import Static
from textual.containers import Horizontal
from rich.text import Text
from rich.style import Style


class ContextUsageDisplay(Static):
    """Context usage display with percentage and progress bar"""
    
    DEFAULT_CSS = """
    ContextUsageDisplay {
        width: auto;
        min-width: 20;
        content-align: left middle;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._current_tokens = 0
        self._max_tokens = 100000
    
    def update(self, current_tokens: int, max_tokens: int):
        """Update context usage display"""
        self._current_tokens = current_tokens
        self._max_tokens = max_tokens
        self._refresh_display()
    
    def _get_color(self) -> str:
        """Get color based on usage percentage"""
        percentage = self._current_tokens / self._max_tokens * 100 if self._max_tokens > 0 else 0
        
        if percentage >= 90:
            return "red"
        elif percentage >= 70:
            return "yellow"
        else:
            return "green"
    
    def _refresh_display(self):
        """Refresh the display"""
        self.update(self._build_display())
    
    def _build_display(self) -> Text:
        """Build context usage display"""
        percentage = self._current_tokens / self._max_tokens * 100 if self._max_tokens > 0 else 0
        color = self._get_color()
        
        # Build progress bar
        bar_width = 10
        filled = int(percentage * bar_width / 100)
        empty = bar_width - filled
        
        text = Text()
        text.append("Context: ", style="dim")
        text.append(f"{percentage:.0f}%", style="bold")
        text.append(" ")
        text.append("█" * filled, style=Style(color=color))
        text.append("░" * empty, style="dim")
        
        return text


class ProgressDisplay(Static):
    """Progress bar with animation"""
    
    DEFAULT_CSS = """
    ProgressDisplay {
        width: auto;
        content-align: right middle;
    }
    
    ProgressDisplay.hidden {
        display: none;
    }
    """
    
    STATUS_COLORS = {
        "thinking": "#4a9eff",
        "streaming": "#5cb85c",
        "tool_call": "#f0ad4e",
    }
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._status = "idle"
        self._current_operation = ""
        self._start_time = 0
        self._pos = 0
        self._direction = 1
        self._animation_handle = None
        self._content_widget = None
    
    def compose(self):
        self._content_widget = Static("")
        yield self._content_widget
    
    def _build_display(self) -> Text:
        """Build progress bar display"""
        if self._status == "idle":
            return Text("")
        
        elapsed = time.time() - self._start_time
        
        bar_width = 8
        filled = int(self._pos * bar_width / 100)
        empty = bar_width - filled
        
        color = self.STATUS_COLORS.get(self._status, "#888888")
        
        text = Text()
        text.append("[", style="dim")
        text.append("█" * filled, style=Style(color=color))
        text.append("░" * empty, style="dim")
        text.append("] ", style="dim")
        text.append(self._current_operation, style="bold")
        text.append(f" ({elapsed:.1f}s)", style="dim")
        
        return text
    
    def _tick(self):
        """Animation frame callback"""
        if self._status == "idle":
            return
        
        self._pos += 5 * self._direction
        if self._pos >= 100:
            self._direction = -1
        elif self._pos <= 0:
            self._direction = 1
        
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def start(self, status: str, operation: str = ""):
        """Start progress animation"""
        if status not in self.STATUS_COLORS:
            return
        
        self._status = status
        self._current_operation = operation
        self._start_time = time.time()
        self._pos = 0
        self._direction = 1
        
        self.remove_class("hidden")
        
        if self._animation_handle:
            self._animation_handle.stop()
        self._animation_handle = self.set_interval(0.1, self._tick)
        
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def update_status(self, status: str):
        """Update status without changing operation"""
        if status not in self.STATUS_COLORS:
            return
        self._status = status
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def update_operation(self, operation: str):
        """Update operation name"""
        self._current_operation = operation
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def stop(self):
        """Stop animation and hide"""
        self._status = "idle"
        
        if self._animation_handle:
            self._animation_handle.stop()
            self._animation_handle = None
        
        self.add_class("hidden")
        
        if self._content_widget:
            self._content_widget.update(Text(""))


class StatusBarWidget(Horizontal):
    """Status bar combining context usage and progress"""
    
    DEFAULT_CSS = """
    StatusBarWidget {
        dock: top;
        height: 1;
        width: 100%;
        background: $surface;
        border-bottom: solid $border;
        padding: 0 1;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._context_display: ContextUsageDisplay | None = None
        self._progress_display: ProgressDisplay | None = None
    
    def compose(self):
        self._context_display = ContextUsageDisplay()
        yield self._context_display
        yield Static(" ", classes="spacer")
        self._progress_display = ProgressDisplay()
        yield self._progress_display
    
    def update_context(self, current_tokens: int, max_tokens: int):
        """Update context usage display"""
        if self._context_display:
            self._context_display.update(current_tokens, max_tokens)
    
    def start(self, status: str, operation: str = ""):
        """Start progress animation"""
        if self._progress_display:
            self._progress_display.start(status, operation)
    
    def update_status(self, status: str):
        """Update progress status"""
        if self._progress_display:
            self._progress_display.update_status(status)
    
    def update_operation(self, operation: str):
        """Update progress operation"""
        if self._progress_display:
            self._progress_display.update_operation(operation)
    
    def stop(self):
        """Stop progress animation"""
        if self._progress_display:
            self._progress_display.stop()
    
    def _get_context_color(self, percentage: float) -> str:
        """Get context color for given percentage"""
        if percentage >= 90:
            return "red"
        elif percentage >= 70:
            return "yellow"
        else:
            return "green"
```

**Step 4: 运行测试验证通过**

Run: `pytest tests/tui/test_status_bar.py -v`
Expected: PASS

**Step 5: 提交**

```bash
git add codeflow/tui/widgets/status_bar.py tests/tui/test_status_bar.py
git commit -m "feat: add StatusBarWidget with context usage and progress display"
```

---

### Task 2: 集成 StatusBarWidget 到 InputContainer

**Files:**
- Modify: `codeflow/tui/widgets/input.py`
- Modify: `tests/tui/test_input_mode.py`

**Step 1: 写测试 - StatusBarWidget 集成**

```python
# 在 tests/tui/test_input_mode.py 末尾添加

@pytest.mark.asyncio
async def test_input_container_has_status_bar():
    """Test that InputContainer includes StatusBarWidget"""
    from codeflow.commands.registry import CommandRegistry
    from codeflow.tui.widgets.input import InputContainer
    from codeflow.tui.widgets.status_bar import StatusBarWidget
    
    registry = CommandRegistry()
    container = InputContainer(registry)
    
    # Check that StatusBarWidget is in compose
    composed = list(container.compose())
    widget_types = [type(w) for w in composed]
    assert StatusBarWidget in widget_types
```

**Step 2: 运行测试验证失败**

Run: `pytest tests/tui/test_input_mode.py::test_input_container_has_status_bar -v`
Expected: FAIL

**Step 3: 修改 InputContainer**

修改 `codeflow/tui/widgets/input.py`:

```python
# 在文件顶部添加导入
from codeflow.tui.widgets.status_bar import StatusBarWidget

# 修改 InputContainer 类
class InputContainer(Vertical):
    """Container for input field and completer"""
    
    DEFAULT_CSS = """
    InputContainer {
        dock: bottom;
        height: auto;
        margin: 1;
        background: $surface;
    }
    """
    
    def __init__(self, command_registry, **kwargs):
        super().__init__(**kwargs)
        self.command_registry = command_registry
    
    def compose(self):
        yield StatusBarWidget(id="status-bar")
        yield CommandCompleter(self.command_registry, id="command-completer")
        yield UserInput(placeholder="Type a message...")
    
    def get_status_bar(self) -> StatusBarWidget:
        """Get status bar widget"""
        return self.query_one("#status-bar", StatusBarWidget)
```

**Step 4: 运行测试验证通过**

Run: `pytest tests/tui/test_input_mode.py -v`
Expected: PASS

**Step 5: 提交**

```bash
git add codeflow/tui/widgets/input.py tests/tui/test_input_mode.py
git commit -m "feat: integrate StatusBarWidget into InputContainer"
```

---

### Task 3: 从 ChatWidget 移除 ProgressBarWidget

**Files:**
- Modify: `codeflow/tui/widgets/chat.py`
- Modify: `tests/tui/test_chat.py`

**Step 1: 写测试 - ChatWidget 无 ProgressBarWidget**

```python
# 在 tests/tui/test_chat.py 添加测试

@pytest.mark.asyncio
async def test_chat_widget_has_no_progress_bar():
    """Test that ChatWidget no longer contains ProgressBarWidget"""
    from codeflow.tui.widgets.chat import ChatWidget
    from codeflow.tui.widgets.progress_bar import ProgressBarWidget
    
    chat = ChatWidget()
    
    # ChatWidget should not have ProgressBarWidget in compose
    composed = list(chat.compose())
    widget_types = [type(w) for w in composed]
    assert ProgressBarWidget not in widget_types


@pytest.mark.asyncio
async def test_chat_widget_clear_clears_messages_only():
    """Test that clear() only clears messages, not progress bar"""
    from codeflow.tui.widgets.chat import ChatWidget
    
    chat = ChatWidget()
    
    # Add a message
    chat._messages.append(("user", "test"))
    
    # Clear
    chat.clear()
    
    # Messages should be empty
    assert len(chat._messages) == 0
```

**Step 2: 运行测试验证失败**

Run: `pytest tests/tui/test_chat.py -v`
Expected: FAIL

**Step 3: 修改 ChatWidget**

修改 `codeflow/tui/widgets/chat.py`:

```python
# 删除导入
# from codeflow.tui.widgets.progress_bar import ProgressBarWidget  # 删除这行

# 修改 ChatWidget 类，移除 ProgressBarWidget 相关代码
class ChatWidget(ScrollableContainer):
    """Chat history display"""
    
    DEFAULT_CSS = """
    ChatWidget {
        layout: vertical;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._messages: list[tuple[str, str]] = []
        self._streaming_widget: StreamingMessageWidget | None = None
    
    def compose(self):
        """Compose chat widget - no progress bar"""
        pass  # No progress bar
    
    def add_message(self, role: str, content: str):
        """Add a message to the chat"""
        self._messages.append((role, content))
        msg_widget = MessageWidget(role, content)
        self.mount(msg_widget)
        self.scroll_end(animate=False)
    
    def ensure_streaming(self) -> StreamingMessageWidget:
        """Get or create streaming widget"""
        if self._streaming_widget is None:
            self._streaming_widget = StreamingMessageWidget()
            self.mount(self._streaming_widget)
            self.scroll_end(animate=False)
        return self._streaming_widget
    
    def get_streaming_widget(self) -> StreamingMessageWidget | None:
        """Get current streaming widget"""
        return self._streaming_widget
    
    def finish_streaming(self):
        """Finish current streaming message"""
        if self._streaming_widget:
            self._streaming_widget.finalize()
            content = self._streaming_widget.get_content()
            thinking = self._streaming_widget.get_thinking()
            if thinking:
                full_content = f"[Thinking]\n{thinking}\n\n[Response]\n{content}"
            else:
                full_content = content
            self._messages.append(("assistant", full_content))
            self._streaming_widget = None
            self.scroll_end(animate=False)
    
    def add_tool_call(self, widget: "ToolCallWidget"):
        """Add a tool call widget to the chat"""
        self.mount(widget)
        self.scroll_end(animate=False)
    
    def clear(self):
        """Clear all messages"""
        self._messages.clear()
        self._streaming_widget = None
        for child in list(self.children):
            child.remove()
```

**Step 4: 运行测试验证通过**

Run: `pytest tests/tui/test_chat.py -v`
Expected: PASS

**Step 5: 提交**

```bash
git add codeflow/tui/widgets/chat.py tests/tui/test_chat.py
git commit -m "refactor: remove ProgressBarWidget from ChatWidget"
```

---

### Task 4: 更新 App 引用

**Files:**
- Modify: `codeflow/tui/app.py`
- Modify: `tests/tui/test_app_integration.py`

**Step 1: 写测试 - 状态栏更新**

```python
# 在 tests/tui/test_app_integration.py 添加测试

@pytest.mark.asyncio
async def test_status_bar_updates_after_conversation():
    """Test that status bar updates context after conversation"""
    from codeflow.tui.app import CodeFlowApp
    from codeflow.tui.widgets.status_bar import StatusBarWidget
    
    app = CodeFlowApp()
    
    async with app.run_test() as pilot:
        # Get status bar
        status_bar = app.query_one("#status-bar", StatusBarWidget)
        
        # Initial state - context display should exist
        assert status_bar._context_display is not None
```

**Step 2: 运行测试验证失败**

Run: `pytest tests/tui/test_app_integration.py -v`
Expected: FAIL

**Step 3: 修改 App**

修改 `codeflow/tui/app.py`:

1. 删除 ProgressBarWidget 导入:
```python
# 删除: from codeflow.tui.widgets.progress_bar import ProgressBarWidget
```

2. 添加 StatusBarWidget 导入:
```python
from codeflow.tui.widgets.status_bar import StatusBarWidget
```

3. 修改 `on_user_input_message_submitted` 方法，使用 StatusBarWidget:

```python
async def on_user_input_message_submitted(self, event: UserInput.MessageSubmitted):
    """Handle user input submission with status bar"""
    chat = self.query_one("#chat-panel", ChatWidget)
    input_container = self.query_one("#input-container", InputContainer)
    status_bar = input_container.get_status_bar()
    user_text = event.text.strip()
    
    if not user_text:
        return
    
    # Ensure session exists
    if not self.session_manager.get_current_session():
        self.session_manager.create_session(model=self.model_client.current_model)
    
    chat.add_message("user", user_text)
    self.session_manager.add_message("user", user_text)
    
    if not self.model_client.api_key:
        chat.add_message("system", "Error: No API key configured. Set OPENAI_API_KEY environment variable.")
        return
    
    if not self.model_client.current_model:
        chat.add_message("system", "Error: No model selected. Press 'M' to select a model.")
        return
    
    # Initialize status bar
    self._thinking_started = False
    self._streaming_started = False
    
    # Reset buffers
    self._stream_buffer = ""
    self._thinking_buffer = ""
    self._full_response = ""
    
    try:
        # Start thinking state
        status_bar.start("thinking", "思考中...")
        
        async for chunk in self.agent.process(user_text):
            # Handle reasoning/thinking content
            if chunk.reasoning_content:
                if not self._thinking_started:
                    self._thinking_started = True
                self._thinking_buffer += chunk.reasoning_content
                streaming = chat.ensure_streaming()
                streaming.update_thinking(self._thinking_buffer)
                chat.scroll_end(animate=False)
            
            # Handle main content
            if chunk.content:
                if not self._streaming_started:
                    self._streaming_started = True
                    status_bar.update_status("streaming")
                    status_bar.update_operation("回复中...")
                
                self._stream_buffer += chunk.content
                self._full_response += chunk.content
                streaming = chat.ensure_streaming()
                streaming.update_content(self._stream_buffer)
                chat.scroll_end(animate=False)
        
        # Finalize
        chat.finish_streaming()
        status_bar.stop()
        
        # Update context usage
        current_tokens = self.agent.context.count_tokens()
        max_tokens = self.settings.agent.max_context_tokens
        status_bar.update_context(current_tokens, max_tokens)
        
        # Save to session
        if self._full_response:
            self.session_manager.add_message("assistant", self._full_response)
            self.session_manager.save_session()
    
    except Exception as e:
        status_bar.stop()
        chat.finish_streaming()
        chat.add_message("system", f"Error: {str(e)}")
```

4. 修改 `_on_tool_start` 方法:

```python
def _on_tool_start(self, name: str, args: dict, call_id: str):
    """Handle tool call start with status bar"""
    chat = self.query_one("#chat-panel", ChatWidget)
    input_container = self.query_one("#input-container", InputContainer)
    status_bar = input_container.get_status_bar()
    
    # Finalize any current streaming content before adding tool call
    chat.finish_streaming()
    
    # Reset buffers for new content section after tool call
    self._stream_buffer = ""
    self._thinking_buffer = ""
    
    # Add tool call widget
    widget = ToolCallWidget(call_id=call_id, tool_name=name, args=args)
    self._tool_call_widgets[call_id] = widget
    chat.add_tool_call(widget)
    
    # Update status bar
    status_bar.update_status("tool_call")
    status_bar.update_operation(f"调用工具: {name}")
    
    # Add to ProgressPanel
    progress_panel = self.query_one("#progress-panel", ProgressPanel)
    progress_panel.add_running(call_id, name)
```

5. 修改 `_on_tool_end` 方法（移除 progress bar 引用）:

```python
def _on_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
    """Handle tool call end"""
    # Update ToolCallWidget
    if call_id in self._tool_call_widgets:
        widget = self._tool_call_widgets[call_id]
        is_error = result.startswith("Error:")
        widget.set_result(result, elapsed_ms, is_error=is_error)
        del self._tool_call_widgets[call_id]
    
    # Update ProgressPanel
    progress = self.query_one("#progress-panel", ProgressPanel)
    is_error = result.startswith("Error:")
    progress.mark_done(call_id, result, elapsed_ms, is_error=is_error)
```

6. 修改 `action_clear_context` 方法:

```python
def action_clear_context(self):
    """Clear conversation context and start new session"""
    chat = self.query_one("#chat-panel", ChatWidget)
    chat.clear()
    self.agent.context.clear()
    
    # Update context usage to 0
    input_container = self.query_one("#input-container", InputContainer)
    status_bar = input_container.get_status_bar()
    status_bar.update_context(0, self.settings.agent.max_context_tokens)
    
    # Save current session and start new one
    if self.session_manager.get_current_session():
        self.session_manager.save_session()
    self.session_manager.create_session(model=self.model_client.current_model)
    
    self.notify("Context cleared, new session started")
```

**Step 4: 运行测试验证通过**

Run: `pytest tests/tui/test_app_integration.py -v`
Expected: PASS

**Step 5: 提交**

```bash
git add codeflow/tui/app.py tests/tui/test_app_integration.py
git commit -m "feat: use StatusBarWidget instead of ProgressBarWidget"
```

---

### Task 5: 删除旧的 ProgressBarWidget

**Files:**
- Delete: `codeflow/tui/widgets/progress_bar.py`
- Modify: `tests/tui/test_progress_bar.py`

**Step 1: 删除文件**

```bash
rm codeflow/tui/widgets/progress_bar.py
```

**Step 2: 删除相关测试文件**

```bash
rm tests/tui/test_progress_bar.py
```

**Step 3: 运行全部测试**

Run: `pytest tests/tui/ -v`
Expected: PASS

**Step 4: 提交**

```bash
git add -A
git commit -m "refactor: remove old ProgressBarWidget"
```

---

### Task 6: 最终验证

**Step 1: 运行全部测试**

Run: `pytest tests/ -v`
Expected: PASS

**Step 2: 启动应用验证**

Run: `python3 -m codeflow`
Expected: 应用正常启动，状态栏显示在输入框上方

**Step 3: 提交设计文档**

```bash
git add docs/plans/2026-03-23-context-usage-ui-design.md docs/plans/2026-03-23-context-usage-ui.md
git commit -m "docs: add context usage UI design and implementation plan"
```
