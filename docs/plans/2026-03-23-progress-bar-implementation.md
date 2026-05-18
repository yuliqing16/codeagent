# 聊天面板底部进度条实现计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在聊天面板底部添加动态进度条，显示消息处理过程中的实时状态

**Architecture:** 新建独立的 `ProgressBarWidget` 组件，使用 `set_interval` 实现动画帧更新，通过 `start/stop` 方法控制生命周期，集成到 `app.py` 的消息处理逻辑中

**Tech Stack:** Textual (TUI framework), Rich (progress bar rendering), Python asyncio

---

## Task 1: 创建进度条组件基础结构

**Files:**
- Create: `codeflow/tui/widgets/progress_bar.py`
- Test: `tests/tui/test_progress_bar.py`

**Step 1: 写失败的测试**

```python
# tests/tui/test_progress_bar.py
import pytest
from codeflow.tui.widgets.progress_bar import ProgressBarWidget


def test_progress_bar_initial_state():
    """Test initial state is idle"""
    bar = ProgressBarWidget()
    assert bar._status == "idle"
    assert bar._current_operation == ""
    assert bar._start_time == 0
    assert bar._pos == 0
    assert bar._direction == 1


def test_progress_bar_start():
    """Test starting progress animation"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    
    assert bar._status == "thinking"
    assert bar._current_operation == "思考中..."
    assert bar._start_time > 0
    assert bar._animation_handle is not None


def test_progress_bar_update_operation():
    """Test updating operation name"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    bar.update_operation("调用工具: read_file")
    
    assert bar._current_operation == "调用工具: read_file"


def test_progress_bar_update_status():
    """Test updating status"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    bar.update_status("streaming")
    
    assert bar._status == "streaming"


def test_progress_bar_stop():
    """Test stopping animation"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    bar.stop()
    
    assert bar._status == "idle"
    assert bar._animation_handle is None
```

**Step 2: 运行测试验证失败**

```bash
pytest tests/tui/test_progress_bar.py -v
```

Expected: FAIL with "ModuleNotFoundError: No module named 'codeflow.tui.widgets.progress_bar'"

**Step 3: 写最小实现**

```python
# codeflow/tui/widgets/progress_bar.py
"""Progress bar widget for chat panel bottom"""

import time
from textual.widgets import Static
from rich.text import Text
from rich.style import Style


class ProgressBarWidget(Static):
    """Dynamic progress bar with animation"""
    
    DEFAULT_CSS = """
    ProgressBarWidget {
        height: auto;
        min-height: 1;
        max-height: 3;
        padding: 0 1;
        background: $surface;
        border-top: solid $border;
    }
    
    ProgressBarWidget.hidden {
        display: none;
    }
    
    ProgressBarWidget.thinking {
        border-top: solid $primary;
    }
    
    ProgressBarWidget.streaming {
        border-top: solid $success;
    }
    
    ProgressBarWidget.tool_call {
        border-top: solid $warning;
    }
    """
    
    STATUS_COLORS = {
        "thinking": "#4a9eff",  # 蓝色
        "streaming": "#5cb85c",  # 绿色
        "tool_call": "#f0ad4e",  # 黄色
    }
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._status = "idle"
        self._current_operation = ""
        self._start_time = 0
        self._elapsed = 0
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
        
        # Calculate elapsed time
        self._elapsed = time.time() - self._start_time
        
        # Build progress bar
        bar_width = 20
        filled = int(self._pos * bar_width / 100)
        empty = bar_width - filled
        
        color = self.STATUS_COLORS.get(self._status, "#888888")
        
        text = Text()
        text.append("[", style="dim")
        text.append("█" * filled, style=Style(color=color))
        text.append("░" * empty, style="dim")
        text.append("] ", style="dim")
        text.append(self._current_operation, style="bold")
        text.append(f" ({self._elapsed:.1f}s)", style="dim")
        
        return text
    
    def _animate(self):
        """Animation frame callback"""
        if self._status == "idle":
            return
        
        # Update position
        self._pos += 5 * self._direction
        if self._pos >= 100:
            self._direction = -1
        elif self._pos <= 0:
            self._direction = 1
        
        # Refresh display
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
        
        # Remove all status classes
        self.remove_class("idle", "thinking", "streaming", "tool_call")
        self.add_class(status)
        
        # Start animation
        if self._animation_handle:
            self._animation_handle.stop()
        self._animation_handle = self.set_interval(0.1, self._animate)
        
        # Initial display
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def update_operation(self, operation: str):
        """Update operation name"""
        self._current_operation = operation
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def update_status(self, status: str):
        """Update status without changing operation"""
        if status not in self.STATUS_COLORS:
            return
        
        old_status = self._status
        self._status = status
        
        # Update CSS classes
        self.remove_class(old_status)
        self.add_class(status)
        
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def stop(self, hide: bool = True):
        """Stop animation and optionally hide"""
        self._status = "idle"
        
        if self._animation_handle:
            self._animation_handle.stop()
            self._animation_handle = None
        
        if hide:
            self.add_class("hidden")
            self.remove_class("thinking", "streaming", "tool_call")
        
        if self._content_widget:
            self._content_widget.update(Text(""))
    
    def reset(self):
        """Reset to initial state"""
        self.stop()
        self._current_operation = ""
        self._start_time = 0
        self._elapsed = 0
        self._pos = 0
        self._direction = 1
```

**Step 4: 运行测试验证通过**

```bash
pytest tests/tui/test_progress_bar.py -v
```

Expected: PASS (5 tests)

**Step 5: Commit**

```bash
git add codeflow/tui/widgets/progress_bar.py tests/tui/test_progress_bar.py
git commit -m "feat: add ProgressBarWidget component"
```

---

## Task 2: 添加动画和状态转换测试

**Files:**
- Modify: `tests/tui/test_progress_bar.py`

**Step 1: 添加动画测试**

```python
# tests/tui/test_progress_bar.py (append)
import time


def test_progress_bar_animation_position():
    """Test animation position changes"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    
    # Wait for a few animation frames
    time.sleep(0.25)
    
    # Position should have changed from 0
    assert bar._pos != 0


def test_progress_bar_animation_direction():
    """Test animation direction changes at boundaries"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    
    # Manually set position to test boundary
    bar._pos = 95
    bar._animate()
    
    # Should have changed direction
    assert bar._direction == -1


def test_progress_bar_status_transition():
    """Test status transition preserves operation"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    
    bar.update_status("streaming")
    
    assert bar._status == "streaming"
    assert bar._current_operation == "思考中..."


def test_progress_bar_stop_hides():
    """Test stop hides widget"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    
    bar.stop(hide=True)
    
    assert "hidden" in bar.classes


def test_progress_bar_stop_no_hide():
    """Test stop without hide keeps visible"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    
    bar.stop(hide=False)
    
    assert "hidden" not in bar.classes


def test_progress_bar_multiple_starts():
    """Test starting multiple times resets state"""
    bar = ProgressBarWidget()
    bar.start("thinking", "思考中...")
    time.sleep(0.1)
    
    bar.start("streaming", "回复中...")
    
    assert bar._status == "streaming"
    assert bar._current_operation == "回复中..."
    assert bar._start_time > 0
```

**Step 2: 运行测试**

```bash
pytest tests/tui/test_progress_bar.py -v
```

Expected: PASS (11 tests)

**Step 3: Commit**

```bash
git add tests/tui/test_progress_bar.py
git commit -m "test: add progress bar animation tests"
```

---

## Task 3: 集成到 ChatWidget

**Files:**
- Modify: `codeflow/tui/widgets/chat.py`

**Step 1: 添加进度条到 ChatWidget**

```python
# codeflow/tui/widgets/chat.py
from codeflow.tui.widgets.progress_bar import ProgressBarWidget


class ChatWidget(ScrollableContainer):
    """Chat history display with integrated progress bar"""
    
    DEFAULT_CSS = """
    ChatWidget {
        layout: vertical;
    }
    
    #chat-messages {
        height: 1fr;
        overflow-y: auto;
    }
    
    #chat-progress {
        dock: bottom;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._messages: list[tuple[str, str]] = []
        self._streaming_widget: StreamingMessageWidget | None = None
        self._progress_bar: ProgressBarWidget | None = None
    
    def compose(self):
        """Compose chat widget with progress bar"""
        with Vertical(id="chat-messages"):
            yield Static("")  # Placeholder for messages
        yield ProgressBarWidget(id="chat-progress")
    
    def on_mount(self):
        """Store progress bar reference"""
        self._progress_bar = self.query_one("#chat-progress", ProgressBarWidget)
        # Hide initially
        self._progress_bar.stop()
    
    def add_message(self, role: str, content: str):
        """Add a message to the chat"""
        self._messages.append((role, content))
        msg_widget = MessageWidget(role, content)
        messages_container = self.query_one("#chat-messages")
        messages_container.mount(msg_widget)
        self.scroll_end(animate=False)
    
    def ensure_streaming(self) -> StreamingMessageWidget:
        """Get or create streaming widget"""
        if self._streaming_widget is None:
            self._streaming_widget = StreamingMessageWidget()
            messages_container = self.query_one("#chat-messages")
            messages_container.mount(self._streaming_widget)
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
        messages_container = self.query_one("#chat-messages")
        messages_container.mount(widget)
        self.scroll_end(animate=False)
    
    def get_progress_bar(self) -> ProgressBarWidget | None:
        """Get progress bar widget"""
        return self._progress_bar
    
    def clear(self):
        """Clear all messages"""
        self._messages.clear()
        self._streaming_widget = None
        messages_container = self.query_one("#chat-messages")
        for child in list(messages_container.children):
            child.remove()
```

**Step 2: 验证 ChatWidget 仍然可用**

```bash
python3 -c "from codeflow.tui.widgets.chat import ChatWidget; print('OK')"
```

Expected: OK

**Step 3: Commit**

```bash
git add codeflow/tui/widgets/chat.py
git commit -m "feat: integrate progress bar into ChatWidget"
```

---

## Task 4: 集成到 app.py 消息处理

**Files:**
- Modify: `codeflow/tui/app.py`

**Step 1: 添加进度条状态管理**

```python
# codeflow/tui/app.py

class CodeFlowApp(App):
    """CodeFlow TUI Application"""
    
    def __init__(self, debug: bool = False):
        super().__init__()
        # ... existing code ...
        self._thinking_started = False
        self._streaming_started = False
    
    async def on_user_input_message_submitted(self, event: UserInput.MessageSubmitted):
        """Handle user input submission with progress bar"""
        chat = self.query_one("#chat-panel", ChatWidget)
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
        
        # Initialize progress bar
        progress = chat.get_progress_bar()
        self._thinking_started = False
        self._streaming_started = False
        
        # Reset buffers
        self._stream_buffer = ""
        self._thinking_buffer = ""
        self._full_response = ""
        
        try:
            # Start thinking state
            progress.start("thinking", "思考中...")
            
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
                        progress.update_status("streaming")
                        progress.update_operation("回复中...")
                    
                    self._stream_buffer += chunk.content
                    self._full_response += chunk.content
                    streaming = chat.ensure_streaming()
                    streaming.update_content(self._stream_buffer)
                    chat.scroll_end(animate=False)
            
            # Finalize
            chat.finish_streaming()
            progress.stop()
            
            # Save to session
            if self._full_response:
                self.session_manager.add_message("assistant", self._full_response)
                self.session_manager.save_session()
        
        except Exception as e:
            progress.stop()
            chat.finish_streaming()
            chat.add_message("system", f"Error: {str(e)}")
```

**Step 2: 添加工具调用进度条状态**

```python
# codeflow/tui/app.py

    def _on_tool_start(self, name: str, args: dict, call_id: str):
        """Handle tool call start with progress bar"""
        chat = self.query_one("#chat-panel", ChatWidget)
        
        # Finalize any current streaming content before adding tool call
        chat.finish_streaming()
        
        # Reset buffers for new content section after tool call
        self._stream_buffer = ""
        self._thinking_buffer = ""
        
        # Add tool call widget
        widget = ToolCallWidget(call_id=call_id, tool_name=name, args=args)
        self._tool_call_widgets[call_id] = widget
        chat.add_tool_call(widget)
        
        # Update progress bar
        progress = chat.get_progress_bar()
        progress.update_status("tool_call")
        progress.update_operation(f"调用工具: {name}")
        
        # Add to ProgressPanel
        progress_panel = self.query_one("#progress-panel", ProgressPanel)
        progress_panel.add_running(call_id, name)
```

**Step 3: 验证 app.py 语法**

```bash
python3 -c "from codeflow.tui.app import CodeFlowApp; print('OK')"
```

Expected: OK

**Step 4: Commit**

```bash
git add codeflow/tui/app.py
git commit -m "feat: integrate progress bar into message processing"
```

---

## Task 5: 更新 widgets/__init__.py

**Files:**
- Modify: `codeflow/tui/widgets/__init__.py`

**Step 1: 添加 ProgressBarWidget 导出**

```python
"""Custom TUI widgets"""

from codeflow.tui.widgets.chat import ChatWidget
from codeflow.tui.widgets.input import UserInput
from codeflow.tui.widgets.preview import PreviewWidget
from codeflow.tui.widgets.progress import ProgressPanel
from codeflow.tui.widgets.progress_bar import ProgressBarWidget
from codeflow.tui.widgets.tool_call import ToolCallWidget

__all__ = [
    "ChatWidget",
    "UserInput",
    "PreviewWidget",
    "ProgressPanel",
    "ProgressBarWidget",
    "ToolCallWidget"
]
```

**Step 2: 验证导入**

```bash
python3 -c "from codeflow.tui.widgets import ProgressBarWidget; print('OK')"
```

Expected: OK

**Step 3: Commit**

```bash
git add codeflow/tui/widgets/__init__.py
git commit -m "feat: export ProgressBarWidget"
```

---

## Task 6: 运行完整测试套件

**Step 1: 运行所有测试**

```bash
pytest tests/ -v
```

Expected: All tests pass

**Step 2: 如果有失败，修复后重新运行**

```bash
# 修复任何失败的测试
pytest tests/ -v
```

Expected: All tests pass

**Step 3: Commit test fixes if any**

```bash
git add -A
git commit -m "fix: resolve test failures"
```

---

## Task 7: 验证启动

**Step 1: 启动应用**

```bash
python3 -m codeflow
```

Expected: Application starts without errors

**Step 2: 测试进度条显示**

1. 发送消息
2. 验证进度条显示"思考中..."
3. 验证进度条显示"回复中..."
4. 验证进度条在完成后隐藏

**Step 3: Commit if any UI fixes needed**

```bash
git add -A
git commit -m "fix: adjust progress bar UI"
```

---

## 执行方式选择

计划已保存到 `docs/plans/2026-03-23-progress-bar-design.md`。两种执行方式：

**1. Subagent-Driven（本会话）** - 我为每个任务分派新的 subagent，在任务间进行审查，快速迭代

**2. Parallel Session（单独会话）** - 在新会话中使用 executing-plans 批量执行，带检查点

选择哪种方式？
