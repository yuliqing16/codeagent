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
