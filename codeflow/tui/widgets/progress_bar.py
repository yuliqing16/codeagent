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
        
        # Remove all status classes and hidden class
        self.remove_class("hidden", "idle", "thinking", "streaming", "tool_call")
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
