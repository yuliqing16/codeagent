"""Tests for StatusBarWidget"""

import pytest
from textual.app import App
from textual.widgets import Static
from rich.text import Text
from codeflow.tui.widgets.status_bar import (
    StatusBarWidget,
    ContextUsageDisplay,
    ProgressDisplay,
)


class StatusBarTestApp(App):
    def compose(self):
        yield StatusBarWidget()


@pytest.mark.asyncio
async def test_status_bar_renders_context_percentage():
    """Test that status bar displays context percentage"""
    async with StatusBarTestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)
        status_bar.update_context(45, 100)
        
        # Should show percentage
        content = status_bar._context_display._format_display()
        assert "45%" in str(content)


@pytest.mark.asyncio
async def test_status_bar_color_segments():
    """Test color changes based on percentage using >= threshold"""
    # Green for < 70%
    assert ContextUsageDisplay()._get_color() == "green"  # 0% (0/100000)
    
    # Create instance and test color logic
    display = ContextUsageDisplay()
    
    # Green for < 70%
    display._current_tokens = 50
    display._max_tokens = 100
    assert display._get_color() == "green"
    
    display._current_tokens = 69
    assert display._get_color() == "green"
    
    # Yellow for 70% - < 90%
    display._current_tokens = 70
    assert display._get_color() == "yellow"
    
    display._current_tokens = 89
    assert display._get_color() == "yellow"
    
    # Red for >= 90%
    display._current_tokens = 90
    assert display._get_color() == "red"
    
    display._current_tokens = 100
    assert display._get_color() == "red"


@pytest.mark.asyncio
async def test_context_usage_with_zero_max_tokens():
    """Test context usage display when max_tokens is 0"""
    async with StatusBarTestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)
        
        # Should handle max_tokens = 0 gracefully
        status_bar.update_context(1000, 0)
        
        # Should display 0% without error
        content = status_bar._context_display._format_display()
        assert "0%" in str(content)


@pytest.mark.asyncio
async def test_progress_animation_start_stop():
    """Test progress bar animation starts and stops"""
    async with StatusBarTestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)
        
        # Start progress
        status_bar.start("thinking", "思考中...")
        assert status_bar._progress_display._status == "thinking"
        assert status_bar._progress_display._current_operation == "思考中..."
        
        # Stop progress
        status_bar.stop()
        assert status_bar._progress_display._status == "idle"


@pytest.mark.asyncio
async def test_progress_update_status():
    """Test update_status() method changes status"""
    async with StatusBarTestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)
        
        # Start with thinking
        status_bar.start("thinking", "处理中")
        assert status_bar._progress_display._status == "thinking"
        
        # Update status to streaming
        status_bar.update_status("streaming")
        assert status_bar._progress_display._status == "streaming"
        # Operation should remain unchanged
        assert status_bar._progress_display._current_operation == "处理中"
        
        status_bar.stop()


@pytest.mark.asyncio
async def test_progress_update_operation():
    """Test update_operation() method changes operation text"""
    async with StatusBarTestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)
        
        # Start with initial operation
        status_bar.start("thinking", "初始操作")
        assert status_bar._progress_display._current_operation == "初始操作"
        
        # Update operation
        status_bar.update_operation("新操作")
        assert status_bar._progress_display._current_operation == "新操作"
        # Status should remain unchanged
        assert status_bar._progress_display._status == "thinking"
        
        status_bar.stop()


def test_context_usage_display_returns_styled_text():
    """Context display should use Rich Text so warning colors are actually rendered"""
    display = ContextUsageDisplay()
    display.set_context(95, 100)

    content = display._format_display()

    assert isinstance(content, Text)
    assert any("red" in str(span.style) for span in content.spans)


@pytest.mark.asyncio
async def test_status_bar_renders_verification_status():
    async with StatusBarTestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)

        status_bar.update_verification("failed")

        assert status_bar._verification_display is not None
        assert "Verify: failed" in str(status_bar._verification_display.render())


def test_progress_display_uses_inline_unboxed_style():
    """Activity indicator should not use its old bordered pill styling"""
    assert "border: round" not in ProgressDisplay.DEFAULT_CSS
    assert "background: #0f1723" not in ProgressDisplay.DEFAULT_CSS


@pytest.mark.asyncio
async def test_subagent_progress_does_not_restart_animation_timer():
    async with StatusBarTestApp().run_test() as pilot:
        status_bar = pilot.app.query_one(StatusBarWidget)

        status_bar.on_subagent_started("first")
        first_handle = status_bar._progress_display._animation_handle

        status_bar.on_subagent_progress("second")

        assert status_bar._progress_display._animation_handle is first_handle
        assert status_bar._progress_display._current_operation == "SubAgent: second"
