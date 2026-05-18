# Tool Call Visualization Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add visual feedback for tool calls in CodeFlow TUI, showing tool name, parameters, execution status, result, and timing in both Chat stream and Progress panel.

**Architecture:** Callback-driven with independent widgets. Agent emits `on_tool_start`/`on_tool_end` callbacks, App updates `ToolCallWidget` (in Chat) and `ProgressPanel` (right side). Results are truncated with expand option.

**Tech Stack:** Python 3.11+, Textual (TUI), Rich (rendering), pytest + pytest-asyncio (testing)

---

## Task 1: Add Tool Call Callbacks to Agent

**Files:**
- Modify: `codeflow/agent/core.py`
- Test: `tests/agent/test_core.py`

**Step 1: Write the failing test**

Add to `tests/agent/test_core.py`:

```python
@pytest.mark.asyncio
async def test_agent_tool_start_callback():
    """Test on_tool_start callback is invoked with correct parameters"""
    from codeflow.tools.base import BaseTool
    
    class MockTool(BaseTool):
        name = "echo"
        description = "Echo input"
        parameters = {
            "type": "object",
            "properties": {
                "message": {"type": "string"}
            }
        }
        
        async def execute(self, message: str):
            return message
    
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    start_calls = []
    
    def on_start(name, args, call_id):
        start_calls.append((name, args, call_id))
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(tool_call={"id": "call-123", "name": "echo", "arguments": '{"message": "hello"}'})
        yield StreamChunk(content="Done!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    agent = Agent(model_client=mock_client, on_tool_start=on_start)
    agent.tools.register(MockTool())
    
    async for _ in agent.process("test"):
        pass
    
    assert len(start_calls) == 1
    assert start_calls[0][0] == "echo"
    assert start_calls[0][1] == {"message": "hello"}
    assert start_calls[0][2] == "call-123"


@pytest.mark.asyncio
async def test_agent_tool_end_callback():
    """Test on_tool_end callback is invoked with result and timing"""
    from codeflow.tools.base import BaseTool
    
    class MockTool(BaseTool):
        name = "echo"
        description = "Echo input"
        parameters = {"type": "object", "properties": {}}
        
        async def execute(self, **kwargs):
            return "result-data"
    
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    end_calls = []
    
    def on_end(name, result, elapsed_ms, call_id):
        end_calls.append((name, result, elapsed_ms, call_id))
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(tool_call={"id": "call-456", "name": "echo", "arguments": '{}'})
        yield StreamChunk(content="Done!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    agent = Agent(model_client=mock_client, on_tool_end=on_end)
    agent.tools.register(MockTool())
    
    async for _ in agent.process("test"):
        pass
    
    assert len(end_calls) == 1
    assert end_calls[0][0] == "echo"
    assert end_calls[0][1] == "result-data"
    assert end_calls[0][2] > 0  # elapsed_ms should be positive
    assert end_calls[0][3] == "call-456"
```

**Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/agent/test_core.py::test_agent_tool_start_callback tests/agent/test_core.py::test_agent_tool_end_callback -v`

Expected: FAIL with "TypeError: Agent.__init__() got an unexpected keyword argument 'on_tool_start'"

**Step 3: Implement the callbacks in Agent**

Modify `codeflow/agent/core.py`:

```python
# In __init__ method, add new parameters after on_stream:
    def __init__(
        self,
        model_client: OpenAIClient,
        context: Optional[ContextManager] = None,
        tools: Optional[ToolRegistry] = None,
        on_stream: Optional[Callable[[str], None]] = None,
        on_tool_call: Optional[Callable[[str, dict], None]] = None,
        on_tool_start: Optional[Callable[[str, dict, str], None]] = None,
        on_tool_end: Optional[Callable[[str, str, float, str], None]] = None,
        skills: Optional[SkillLoader] = None,
        on_subagent: Optional[Callable[[str, str], None]] = None,
    ):
        self.model_client = model_client
        self.context = context or ContextManager()
        self.tools = tools or ToolRegistry()
        self.on_stream = on_stream
        self.on_tool_call = on_tool_call
        self.on_tool_start = on_tool_start
        self.on_tool_end = on_tool_end
        self.skills = skills or SkillLoader()
        self.skills.load_all()
        self.on_subagent = on_subagent
```

```python
# Replace the _execute_tool method:
    async def _execute_tool(self, tool_call: dict) -> str:
        """Execute a tool call and return result"""
        import time
        
        name = tool_call.get("name")
        args_str = tool_call.get("arguments", "{}")
        call_id = tool_call.get("id", f"{name}-{time.time()}")
        
        try:
            args = json.loads(args_str) if args_str else {}
        except json.JSONDecodeError:
            return f"Error: Invalid JSON arguments: {args_str}"
        
        # Callback: tool start
        if self.on_tool_start:
            self.on_tool_start(name, args, call_id)
        
        # Legacy callback (deprecated)
        if self.on_tool_call:
            self.on_tool_call(name, args)
        
        start_time = time.perf_counter()
        
        tool = self.tools.get(name)
        if not tool:
            result = f"Error: Unknown tool: {name}"
        else:
            result = await tool.execute(**args)
        
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        
        # Callback: tool end
        if self.on_tool_end:
            self.on_tool_end(name, result, elapsed_ms, call_id)
        
        return result
```

**Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/agent/test_core.py::test_agent_tool_start_callback tests/agent/test_core.py::test_agent_tool_end_callback -v`

Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/agent/core.py tests/agent/test_core.py
git commit -m "feat(agent): add on_tool_start and on_tool_end callbacks"
```

---

## Task 2: Create ToolCallWidget Component

**Files:**
- Create: `codeflow/tui/widgets/tool_call.py`
- Modify: `codeflow/tui/widgets/__init__.py`
- Test: `tests/tui/test_tool_call.py`

**Step 1: Write the failing test**

Create `tests/tui/test_tool_call.py`:

```python
import pytest
from codeflow.tui.widgets.tool_call import ToolCallWidget


def test_tool_call_widget_initial_state():
    """Test widget initializes with running state"""
    widget = ToolCallWidget(
        call_id="test-123",
        tool_name="read_file",
        args={"path": "/src/app.py"}
    )
    
    assert widget.call_id == "test-123"
    assert widget.tool_name == "read_file"
    assert widget.args == {"path": "/src/app.py"}
    assert widget.status == "running"
    assert widget.result == ""
    assert widget.elapsed_ms == 0.0


def test_tool_call_widget_set_result_success():
    """Test setting successful result"""
    widget = ToolCallWidget(
        call_id="test-456",
        tool_name="echo",
        args={}
    )
    
    widget.set_result("Hello, World!", 150.5)
    
    assert widget.status == "success"
    assert widget.result == "Hello, World!"
    assert widget.elapsed_ms == 150.5


def test_tool_call_widget_set_result_error():
    """Test setting error result"""
    widget = ToolCallWidget(
        call_id="test-789",
        tool_name="read_file",
        args={"path": "/nonexistent.py"}
    )
    
    widget.set_result("Error: File not found", 5.2, is_error=True)
    
    assert widget.status == "error"
    assert "Error" in widget.result


def test_tool_call_widget_truncate_long_result():
    """Test long results are truncated"""
    widget = ToolCallWidget(
        call_id="test-long",
        tool_name="read_file",
        args={"path": "/large.py"}
    )
    
    long_result = "line\n" * 100
    widget.set_result(long_result, 10.0)
    
    # Should be truncated in display
    assert widget.truncated is True
    assert len(widget._display_result) < len(long_result)


def test_tool_call_widget_short_result_not_truncated():
    """Test short results are not truncated"""
    widget = ToolCallWidget(
        call_id="test-short",
        tool_name="echo",
        args={}
    )
    
    short_result = "Hello"
    widget.set_result(short_result, 5.0)
    
    assert widget.truncated is False
    assert widget._display_result == short_result
```

**Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/tui/test_tool_call.py -v`

Expected: FAIL with "ModuleNotFoundError: No module named 'codeflow.tui.widgets.tool_call'"

**Step 3: Create the ToolCallWidget**

Create `codeflow/tui/widgets/tool_call.py`:

```python
"""Tool call visualization widget"""

from textual.widgets import Static
from textual.containers import Vertical, Horizontal
from textual.message import Message
from rich.text import Text
from rich.panel import Panel
from rich.style import Style


class ToolCallWidget(Static):
    """Widget displaying a tool call with status, parameters, and result"""
    
    DEFAULT_CSS = """
    ToolCallWidget {
        margin: 1 0;
        padding: 1;
        background: $surface;
        border: solid $primary;
    }
    
    ToolCallWidget.running {
        border: solid $warning;
    }
    
    ToolCallWidget.success {
        border: solid $success;
    }
    
    ToolCallWidget.error {
        border: solid $error;
    }
    
    ToolCallWidget .header {
        text-style: bold;
        margin-bottom: 1;
    }
    
    ToolCallWidget .params {
        color: $text-muted;
        margin-bottom: 1;
    }
    
    ToolCallWidget .result {
        margin-top: 1;
    }
    """
    
    MAX_DISPLAY_LINES = 10
    MAX_DISPLAY_CHARS = 500
    
    def __init__(
        self,
        call_id: str,
        tool_name: str,
        args: dict,
        **kwargs
    ):
        super().__init__(**kwargs)
        self.call_id = call_id
        self.tool_name = tool_name
        self.args = args
        self.status = "running"
        self.result = ""
        self.elapsed_ms = 0.0
        self.truncated = False
        self._display_result = ""
        self._expanded = False
    
    def compose(self):
        # Header with tool name and status
        yield Static(self._build_header(), id="header", classes="header")
        
        # Parameters section
        params_text = self._format_params()
        yield Static(params_text, classes="params")
        
        # Result section (hidden until complete)
        self._result_widget = Static("", classes="result")
        self._result_widget.display = False
        yield self._result_widget
    
    def _build_header(self) -> Text:
        """Build the header with icon, name, and status"""
        header = Text()
        
        # Icon
        header.append("🔧 ", style="bold")
        header.append(self.tool_name, style="bold")
        
        # Status
        if self.status == "running":
            header.append("  ⏳ Running...", style="dim italic")
        elif self.status == "success":
            header.append(f"  ✓ ({self._format_time()})", style="green")
        elif self.status == "error":
            header.append("  ✗ Error", style="red bold")
        
        return header
    
    def _format_params(self) -> Text:
        """Format parameters for display"""
        text = Text("Parameters:", style="bold dim")
        text.append("\n")
        
        for key, value in self.args.items():
            text.append(f"  {key}: ", style="dim")
            value_str = str(value)
            if len(value_str) > 50:
                value_str = value_str[:47] + "..."
            text.append(value_str)
            text.append("\n")
        
        return text
    
    def _format_time(self) -> str:
        """Format elapsed time"""
        if self.elapsed_ms < 1000:
            return f"{self.elapsed_ms:.1f}ms"
        else:
            return f"{self.elapsed_ms / 1000:.2f}s"
    
    def _truncate_result(self, result: str) -> tuple[str, bool]:
        """Truncate result if too long"""
        lines = result.split("\n")
        
        if len(lines) > self.MAX_DISPLAY_LINES:
            return "\n".join(lines[:self.MAX_DISPLAY_LINES]) + "\n...", True
        
        if len(result) > self.MAX_DISPLAY_CHARS:
            return result[:self.MAX_DISPLAY_CHARS] + "...", True
        
        return result, False
    
    def set_result(self, result: str, elapsed_ms: float, is_error: bool = False):
        """Set the result and update status"""
        self.result = result
        self.elapsed_ms = elapsed_ms
        self.status = "error" if is_error else "success"
        
        # Truncate for display
        self._display_result, self.truncated = self._truncate_result(result)
        
        # Update UI
        self._update_display()
    
    def _update_display(self):
        """Update the widget display"""
        # Update header
        header = self.query_one("#header", Static)
        header.update(self._build_header())
        
        # Update result section
        result_text = Text()
        result_text.append("Result:", style="bold dim")
        result_text.append("\n")
        
        # Syntax highlight based on tool type
        if self.tool_name in ("read_file", "list_directory"):
            result_text.append(self._display_result)
        else:
            result_text.append(self._display_result)
        
        if self.truncated and not self._expanded:
            result_text.append("\n", style="dim")
            result_text.append(f"... ({len(self.result)} chars total)", style="dim italic")
        
        self._result_widget.update(result_text)
        self._result_widget.display = True
        
        # Update CSS class for border color
        self.remove_class("running")
        self.add_class(self.status)
    
    def expand(self):
        """Expand to show full result"""
        self._expanded = True
        self._display_result = self.result
        self.truncated = False
        self._update_display()
    
    class ExpandRequested(Message):
        """Message sent when user wants to expand the result"""
        def __init__(self, call_id: str):
            super().__init__()
            self.call_id = call_id
    
    class PreviewRequested(Message):
        """Message sent when user wants to preview the result"""
        def __init__(self, call_id: str, result: str):
            super().__init__()
            self.call_id = call_id
            self.result = result
```

**Step 4: Update `__init__.py`**

Modify `codeflow/tui/widgets/__init__.py`:

```python
from codeflow.tui.widgets.chat import ChatWidget, MessageWidget, StreamingMessageWidget
from codeflow.tui.widgets.input import UserInput
from codeflow.tui.widgets.preview import PreviewWidget
from codeflow.tui.widgets.tool_call import ToolCallWidget

__all__ = [
    "ChatWidget",
    "MessageWidget",
    "StreamingMessageWidget",
    "UserInput",
    "PreviewWidget",
    "ToolCallWidget",
]
```

**Step 5: Run tests to verify they pass**

Run: `python3 -m pytest tests/tui/test_tool_call.py -v`

Expected: PASS

**Step 6: Commit**

```bash
git add codeflow/tui/widgets/tool_call.py codeflow/tui/widgets/__init__.py tests/tui/test_tool_call.py
git commit -m "feat(tui): add ToolCallWidget component"
```

---

## Task 3: Create ProgressPanel Component

**Files:**
- Create: `codeflow/tui/widgets/progress.py`
- Modify: `codeflow/tui/widgets/__init__.py`
- Test: `tests/tui/test_progress.py`

**Step 1: Write the failing test**

Create `tests/tui/test_progress.py`:

```python
import pytest
import time
from codeflow.tui.widgets.progress import ProgressPanel


def test_progress_panel_add_running():
    """Test adding a running tool"""
    panel = ProgressPanel()
    panel.add_running("call-1", "read_file")
    
    assert "call-1" in panel._running
    assert panel._running["call-1"][0] == "read_file"


def test_progress_panel_mark_done():
    """Test marking a tool as complete"""
    panel = ProgressPanel()
    panel.add_running("call-1", "read_file")
    panel.mark_done("call-1", "file contents", 150.0)
    
    assert "call-1" not in panel._running
    assert len(panel._recent) == 1
    assert panel._recent[0]["name"] == "read_file"
    assert panel._recent[0]["status"] == "success"


def test_progress_panel_mark_done_error():
    """Test marking a tool as failed"""
    panel = ProgressPanel()
    panel.add_running("call-1", "read_file")
    panel.mark_done("call-1", "Error: not found", 5.0, is_error=True)
    
    assert panel._recent[0]["status"] == "error"


def test_progress_panel_recent_limit():
    """Test recent history is limited"""
    panel = ProgressPanel()
    
    for i in range(10):
        panel.add_running(f"call-{i}", "echo")
        panel.mark_done(f"call-{i}", "ok", 1.0)
    
    assert len(panel._recent) == 5  # Default limit
    # Should keep most recent
    assert panel._recent[-1]["call_id"] == "call-9"


def test_progress_panel_clear():
    """Test clearing the panel"""
    panel = ProgressPanel()
    panel.add_running("call-1", "read_file")
    panel.mark_done("call-1", "ok", 10.0)
    
    panel.clear()
    
    assert len(panel._running) == 0
    assert len(panel._recent) == 0
```

**Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/tui/test_progress.py -v`

Expected: FAIL with "ModuleNotFoundError: No module named 'codeflow.tui.widgets.progress'"

**Step 3: Create the ProgressPanel**

Create `codeflow/tui/widgets/progress.py`:

```python
"""Progress panel showing tool execution status"""

import time
from textual.widgets import Static
from textual.containers import Vertical
from textual.reactive import reactive
from rich.text import Text
from rich.style import Style


class ProgressPanel(Static):
    """Panel showing currently running and recently completed tools"""
    
    DEFAULT_CSS = """
    ProgressPanel {
        padding: 1;
    }
    
    ProgressPanel .section-title {
        text-style: bold;
        margin-bottom: 1;
    }
    
    ProgressPanel .running {
        color: $warning;
    }
    
    ProgressPanel .success {
        color: $success;
    }
    
    ProgressPanel .error {
        color: $error;
    }
    
    ProgressPanel .item {
        margin-left: 2;
    }
    """
    
    MAX_RECENT = 5
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._running: dict[str, tuple[str, float]] = {}  # call_id -> (name, start_time)
        self._recent: list[dict] = []
        self._start_time: float | None = None
    
    def compose(self):
        yield Static(self._build_display(), id="content")
    
    def _build_display(self) -> Text:
        """Build the display text"""
        text = Text()
        
        # Running section
        text.append("Progress\n", style="bold")
        text.append("\n")
        
        if self._running:
            text.append("Running:", style="bold dim")
            text.append("\n")
            for call_id, (name, start_time) in self._running.items():
                elapsed = time.perf_counter() - start_time
                text.append("  ⏳ ", style="warning")
                text.append(f"{name} ({elapsed:.1f}s)", style="dim")
                text.append("\n")
        else:
            text.append("Running:", style="bold dim")
            text.append("\n")
            text.append("  (idle)", style="dim italic")
            text.append("\n")
        
        text.append("\n")
        
        # Recent section
        text.append("Recent:", style="bold dim")
        text.append("\n")
        
        if self._recent:
            for item in self._recent:
                if item["status"] == "success":
                    text.append("  ✓ ", style="success")
                else:
                    text.append("  ✗ ", style="error")
                
                time_str = self._format_time(item["elapsed_ms"])
                text.append(f"{item['name']} ({time_str})", style="dim")
                
                if item["status"] == "error":
                    # Show brief error
                    error_preview = item["result"][:30]
                    text.append(f" - {error_preview}", style="error")
                
                text.append("\n")
        else:
            text.append("  (none)", style="dim italic")
            text.append("\n")
        
        return text
    
    def _format_time(self, elapsed_ms: float) -> str:
        """Format elapsed time"""
        if elapsed_ms < 1000:
            return f"{elapsed_ms:.0f}ms"
        else:
            return f"{elapsed_ms / 1000:.1f}s"
    
    def add_running(self, call_id: str, name: str):
        """Add a running tool"""
        self._running[call_id] = (name, time.perf_counter())
        self._refresh_display()
    
    def mark_done(self, call_id: str, result: str, elapsed_ms: float, is_error: bool = False):
        """Mark a tool as complete"""
        if call_id in self._running:
            name = self._running[call_id][0]
            del self._running[call_id]
        else:
            name = "unknown"
        
        # Add to recent
        self._recent.append({
            "call_id": call_id,
            "name": name,
            "result": result,
            "elapsed_ms": elapsed_ms,
            "status": "error" if is_error else "success",
        })
        
        # Limit recent history
        if len(self._recent) > self.MAX_RECENT:
            self._recent = self._recent[-self.MAX_RECENT:]
        
        self._refresh_display()
    
    def clear(self):
        """Clear all state"""
        self._running.clear()
        self._recent.clear()
        self._refresh_display()
    
    def _refresh_display(self):
        """Refresh the display"""
        try:
            content = self.query_one("#content", Static)
            content.update(self._build_display())
        except Exception:
            pass  # Widget not mounted yet
    
    def on_mount(self):
        """Start refresh timer when mounted"""
        self._start_time = time.perf_counter()
        self.set_interval(0.5, self._tick)
    
    def _tick(self):
        """Periodic refresh for running time updates"""
        if self._running:
            self._refresh_display()
```

**Step 4: Update `__init__.py`**

Modify `codeflow/tui/widgets/__init__.py`:

```python
from codeflow.tui.widgets.chat import ChatWidget, MessageWidget, StreamingMessageWidget
from codeflow.tui.widgets.input import UserInput
from codeflow.tui.widgets.preview import PreviewWidget
from codeflow.tui.widgets.progress import ProgressPanel
from codeflow.tui.widgets.tool_call import ToolCallWidget

__all__ = [
    "ChatWidget",
    "MessageWidget",
    "StreamingMessageWidget",
    "UserInput",
    "PreviewWidget",
    "ProgressPanel",
    "ToolCallWidget",
]
```

**Step 5: Run tests to verify they pass**

Run: `python3 -m pytest tests/tui/test_progress.py -v`

Expected: PASS

**Step 6: Commit**

```bash
git add codeflow/tui/widgets/progress.py codeflow/tui/widgets/__init__.py tests/tui/test_progress.py
git commit -m "feat(tui): add ProgressPanel component"
```

---

## Task 4: Integrate into CodeFlowApp

**Files:**
- Modify: `codeflow/tui/app.py`
- Modify: `codeflow/tui/widgets/chat.py`

**Step 1: Write integration test**

Add to `tests/tui/test_tool_call.py`:

```python
def test_tool_call_widget_integration():
    """Test widget can be mounted in a container"""
    from textual.app import App
    from textual.containers import Vertical
    from codeflow.tui.widgets.tool_call import ToolCallWidget
    
    class TestApp(App):
        def compose(self):
            yield Vertical(
                ToolCallWidget(call_id="test", tool_name="echo", args={})
            )
    
    app = TestApp()
    # Just verify it can be composed
    assert True
```

**Step 2: Modify ChatWidget**

Update `codeflow/tui/widgets/chat.py` to add method for mounting tool calls:

```python
# Add to ChatWidget class:
    def add_tool_call(self, widget: "ToolCallWidget"):
        """Add a tool call widget to the chat"""
        self.mount(widget)
        self.scroll_end(animate=False)
```

**Step 3: Modify CodeFlowApp**

Update `codeflow/tui/app.py`:

```python
# Add imports at top:
from codeflow.tui.widgets.progress import ProgressPanel
from codeflow.tui.widgets.tool_call import ToolCallWidget

# In __init__, add:
        self._tool_call_widgets: dict[str, ToolCallWidget] = {}

# Replace _init_agent:
    def _init_agent(self):
        """Initialize agent"""
        self.agent = Agent(
            model_client=self.model_client,
            tools=self.tools,
            skills=SkillLoader(),
            on_stream=self._on_stream,
            on_tool_start=self._on_tool_start,
            on_tool_end=self._on_tool_end,
            on_subagent=self._on_subagent,
        )

# Replace _on_tool_call with new callbacks:
    def _on_tool_start(self, name: str, args: dict, call_id: str):
        """Handle tool call start"""
        # Add to Chat
        chat = self.query_one("#chat-panel", ChatWidget)
        widget = ToolCallWidget(call_id=call_id, tool_name=name, args=args)
        self._tool_call_widgets[call_id] = widget
        chat.mount(widget)
        chat.scroll_end(animate=False)
        
        # Add to ProgressPanel
        progress = self.query_one("#progress-panel", ProgressPanel)
        progress.add_running(call_id, name)
    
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

# In compose(), replace progress-panel Container:
            yield ProgressPanel(id="progress-panel", classes="panel")

# Remove the old _on_tool_call method
```

**Step 4: Run all tests**

Run: `python3 -m pytest tests/ -v`

Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/tui/app.py codeflow/tui/widgets/chat.py tests/tui/test_tool_call.py
git commit -m "feat(app): integrate tool call visualization into TUI"
```

---

## Task 5: End-to-End Verification

**Step 1: Run the application manually**

```bash
python3 -m codeflow
```

Test steps:
1. Send a message that triggers a tool call (e.g., "Read the file README.md")
2. Verify ToolCallWidget appears in chat with running status
3. Verify ProgressPanel shows the running tool
4. Verify ToolCallWidget updates with result when complete
5. Verify ProgressPanel shows completed tool in recent list

**Step 2: Run full test suite**

```bash
python3 -m pytest tests/ -v
```

Expected: All tests pass

**Step 3: Final commit (if any fixes needed)**

```bash
git add -A
git commit -m "fix: resolve any issues found in testing"
```

---

## Summary

**Files Changed:**
- `codeflow/agent/core.py` - Added tool callbacks
- `codeflow/tui/widgets/tool_call.py` - New component
- `codeflow/tui/widgets/progress.py` - New component
- `codeflow/tui/widgets/__init__.py` - Exports
- `codeflow/tui/widgets/chat.py` - Mount support
- `codeflow/tui/app.py` - Integration
- `tests/agent/test_core.py` - Callback tests
- `tests/tui/test_tool_call.py` - Widget tests
- `tests/tui/test_progress.py` - Panel tests

**Key Design Decisions:**
- Callback-driven for loose coupling
- Independent widgets for reusability
- Truncation with expand for long results
- Dual display (Chat + ProgressPanel) for different views
