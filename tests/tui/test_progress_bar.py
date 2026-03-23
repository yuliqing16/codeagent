import pytest
from unittest.mock import MagicMock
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
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar.start("thinking", "思考中...")
    
    assert bar._status == "thinking"
    assert bar._current_operation == "思考中..."
    assert bar._start_time > 0
    assert bar._animation_handle is not None
    bar.set_interval.assert_called_once()


def test_progress_bar_update_operation():
    """Test updating operation name"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar.start("thinking", "思考中...")
    bar.update_operation("调用工具: read_file")
    
    assert bar._current_operation == "调用工具: read_file"


def test_progress_bar_update_status():
    """Test updating status"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar.start("thinking", "思考中...")
    bar.update_status("streaming")
    
    assert bar._status == "streaming"


def test_progress_bar_stop():
    """Test stopping animation"""
    bar = ProgressBarWidget()
    mock_handle = MagicMock()
    bar.set_interval = MagicMock(return_value=mock_handle)
    bar.start("thinking", "思考中...")
    bar.stop()
    
    assert bar._status == "idle"
    assert bar._animation_handle is None
    mock_handle.stop.assert_called_once()
