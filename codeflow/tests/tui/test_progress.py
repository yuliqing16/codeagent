import pytest
import time
from codeflow.tui.widgets.progress import ProgressPanel


def test_progress_panel_add_running():
    """Test adding a running tool"""
    panel = ProgressPanel()
    panel.add_running("call-1", "read_file")
    
    assert "call-1" in panel._running_tools
    assert panel._running_tools["call-1"][0] == "read_file"


def test_progress_panel_mark_done():
    """Test marking a tool as complete"""
    panel = ProgressPanel()
    panel.add_running("call-1", "read_file")
    panel.mark_done("call-1", "file contents", 150.0)
    
    assert "call-1" not in panel._running_tools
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
    
    assert len(panel._running_tools) == 0
    assert len(panel._recent) == 0
