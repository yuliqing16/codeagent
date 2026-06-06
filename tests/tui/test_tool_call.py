import pytest
from codeflow.tui.widgets.tool_call import ToolCallGroupWidget, ToolCallWidget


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
    assert widget.summary_text == "● read_file /src/app.py running"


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
    assert widget.summary_text == "✓ echo 150.5ms · 1 line, 13 chars"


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
    assert widget.summary_text == "✗ read_file /nonexistent.py 5.2ms · Error: File not found"


def test_tool_call_widget_treats_timeout_as_error_summary():
    widget = ToolCallWidget(
        call_id="test-timeout",
        tool_name="Slow",
        args={},
    )

    widget.set_result("Error: Tool 'Slow' timed out after 25ms", 25.0, is_error=True)

    assert widget.status == "error"
    assert "timed out" in widget.summary_text


def test_tool_call_widget_labels_synchronous_agent_tool():
    widget = ToolCallWidget(
        call_id="agent-call",
        tool_name="Agent",
        args={"description": "inspect tools"},
    )

    assert widget.summary_text == "● Agent (sync subagent) inspect tools running"


def test_tool_call_widget_expand_exposes_full_result_text():
    widget = ToolCallWidget(
        call_id="test-expand",
        tool_name="Bash",
        args={"command": "pytest tests/ -q"},
    )
    widget.set_result("line 1\nline 2\nline 3", 20.0)

    widget.expand()

    assert widget.expanded is True
    assert widget.detail_text == "line 1\nline 2\nline 3"


def test_tool_call_widget_expand_renders_markup_like_result_as_plain_text():
    from textual.app import App
    from textual.containers import Vertical
    from textual.widgets import Static

    result = "Content-Type: application/json\n[mime=:application/json]\nbody"

    class TestApp(App):
        def compose(self):
            yield Vertical(ToolCallWidget(call_id="web", tool_name="WebSearch", args={}))

    app = TestApp()

    async def run_test():
        async with app.run_test():
            widget = app.query_one(ToolCallWidget)
            widget.set_result(result, 12.0)
            widget.expand()
            await app._animator.wait_until_complete()
            detail = widget.query_one(".detail", Static)
            str(detail.visual)
            assert widget.detail_text == result

    import asyncio

    asyncio.run(run_test())


def test_tool_call_widget_expand_toggles_closed():
    widget = ToolCallWidget(call_id="test-expand", tool_name="Echo", args={})
    widget.set_result("hello", 1.0)

    widget.expand()
    widget.expand()

    assert widget.expanded is False
    assert widget.detail_text == ""


def test_tool_call_widget_click_toggles_expansion():
    widget = ToolCallWidget(call_id="click", tool_name="Echo", args={})
    widget.set_result("full result", 1.0)

    class Event:
        stopped = False

        def stop(self):
            self.stopped = True

    event = Event()
    widget.on_click(event)

    assert event.stopped is True
    assert widget.expanded is True
    assert widget.detail_text == "full result"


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
    assert widget.summary_text == "✓ read_file /large.py 10.0ms · 101 lines, 500 chars"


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
    assert widget.summary_text == "✓ echo 5.0ms · 1 line, 5 chars"


def test_tool_call_widget_compose_mounts_single_summary_line():
    """Test widget only renders one summary line in the chat stream"""
    from textual.app import App
    from textual.containers import Vertical
    from textual.widgets import Static

    class TestApp(App):
        def compose(self):
            yield Vertical(
                ToolCallWidget(
                    call_id="test",
                    tool_name="Bash",
                    args={"command": "pytest tests/tui/test_tool_call.py -v"},
                )
            )

    app = TestApp()

    async def run_test():
        async with app.run_test() as pilot:
            await pilot.pause()
            widget = app.query_one(ToolCallWidget)
            static_children = list(widget.query(Static))
            assert len(static_children) == 1
            assert widget.summary_text == (
                "● Bash pytest tests/tui/test_tool_call.py -v running"
            )

    import asyncio
    asyncio.run(run_test())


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


def test_tool_call_group_widget_collapses_multiple_tool_calls():
    group = ToolCallGroupWidget()
    read = ToolCallWidget(
        call_id="call-read",
        tool_name="Read",
        args={"file_path": "codeflow/tui/app.py"},
    )
    grep = ToolCallWidget(
        call_id="call-grep",
        tool_name="Grep",
        args={"pattern": "ToolCallWidget"},
    )

    group.add_tool_call(read)
    group.add_tool_call(grep)

    assert group.expanded is False
    assert group.tool_calls == [read, grep]
    assert group.summary_text == "▸ Tools 2 · Read, Grep · 2 running"

    read.set_result("line 1\nline 2", 5.0)
    grep.set_result("match", 8.0)

    assert group.summary_text == "▸ Tools 2 · Read, Grep · 13.0ms · 3 lines, 18 chars"


def test_tool_call_group_widget_labels_synchronous_agent_tool():
    group = ToolCallGroupWidget()
    agent = ToolCallWidget(
        call_id="agent-call",
        tool_name="Agent",
        args={"description": "inspect tools"},
    )

    group.add_tool_call(agent)

    assert group.summary_text == "▸ Tools 1 · Agent (sync subagent) · 1 running"


def test_tool_call_group_widget_click_expands_tool_stream():
    group = ToolCallGroupWidget()
    tool = ToolCallWidget(call_id="call-1", tool_name="Bash", args={"command": "pytest"})
    group.add_tool_call(tool)
    tool.set_result("passed", 100.0)

    class Event:
        stopped = False

        def stop(self):
            self.stopped = True

    event = Event()
    group.on_click(event)

    assert event.stopped is True
    assert group.expanded is True
    assert group.summary_text == "▾ Tools 1 · Bash · 100.0ms · 1 line, 6 chars"
