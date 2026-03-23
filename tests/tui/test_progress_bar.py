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


def test_progress_bar_animation_position():
    """Test animation position changes"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar._content_widget = MagicMock()
    bar.start("thinking", "思考中...")
    
    # Get method from class to avoid Textual attribute override
    animate_method = getattr(ProgressBarWidget, '_animate')
    animate_method(bar)
    
    # Position should have changed from 0
    assert bar._pos != 0


def test_progress_bar_animation_direction():
    """Test animation direction changes at boundaries"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar._content_widget = MagicMock()
    bar.start("thinking", "思考中...")
    
    # Manually set position to test boundary
    bar._pos = 95
    animate_method = getattr(ProgressBarWidget, '_animate')
    animate_method(bar)
    
    # Should have changed direction
    assert bar._direction == -1


def test_progress_bar_status_transition():
    """Test status transition preserves operation"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar.start("thinking", "思考中...")
    
    bar.update_status("streaming")
    
    assert bar._status == "streaming"
    assert bar._current_operation == "思考中..."


def test_progress_bar_stop_hides():
    """Test stop hides widget"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar.start("thinking", "思考中...")
    
    bar.stop(hide=True)
    
    assert "hidden" in bar.classes


def test_progress_bar_stop_no_hide():
    """Test stop without hide keeps visible"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar.start("thinking", "思考中...")
    
    bar.stop(hide=False)
    
    assert "hidden" not in bar.classes


def test_progress_bar_multiple_starts():
    """Test starting multiple times resets state"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    bar.start("thinking", "思考中...")
    
    bar.start("streaming", "回复中...")
    
    assert bar._status == "streaming"
    assert bar._current_operation == "回复中..."
    assert bar._start_time > 0


def test_progress_bar_start_removes_hidden():
    """Test start removes hidden class"""
    bar = ProgressBarWidget()
    bar.set_interval = MagicMock(return_value=MagicMock())
    
    # Simulate on_mount calling stop() which adds hidden
    bar.stop(hide=True)
    assert "hidden" in bar.classes
    
    # Start should remove hidden class
    bar.start("thinking", "思考中...")
    assert "hidden" not in bar.classes
    assert "thinking" in bar.classes
