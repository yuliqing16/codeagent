"""Status bar widget combining context usage and progress display"""

import time
from textual.widgets import Static
from textual.containers import Horizontal
from textual._context import NoActiveAppError
from rich.text import Text
from rich.style import Style


class ContextUsageDisplay(Static):
    """Context usage display with percentage and progress bar"""
    
    DEFAULT_CSS = """
    ContextUsageDisplay {
        width: auto;
        min-width: 25;
        content-align: left middle;
        padding: 0 1;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._current_tokens = 0
        self._max_tokens = 100000
        self._refresh_display()
    
    def set_context(self, current_tokens: int, max_tokens: int):
        """Update context usage display"""
        self._current_tokens = current_tokens
        self._max_tokens = max_tokens
        self._refresh_display()

    def _refresh_display(self):
        try:
            self.update(self._format_display())
        except NoActiveAppError:
            pass
    
    def _get_color(self) -> str:
        """Get color based on usage percentage"""
        percentage = self._current_tokens / self._max_tokens * 100 if self._max_tokens > 0 else 0
        
        if percentage >= 90:
            return "red"
        elif percentage >= 70:
            return "yellow"
        else:
            return "green"
    
    def _format_display(self) -> Text:
        """Build context usage display string"""
        percentage = self._current_tokens / self._max_tokens * 100 if self._max_tokens > 0 else 0
        color = self._get_color()
        
        # Build progress bar
        bar_width = 10
        filled = int(percentage * bar_width / 100)
        empty = bar_width - filled
        
        # Format token counts in k (thousands)
        current_k = self._current_tokens / 1000
        max_k = self._max_tokens / 1000
        
        text = Text()
        text.append("Context: ", style="dim")
        text.append(f"{percentage:.0f}%", style=f"bold {color}")
        text.append(" [", style="dim")
        text.append("█" * filled, style=color)
        text.append("░" * empty, style="dim")
        text.append("] ", style="dim")
        text.append(f"[{current_k:.0f}k/{max_k:.0f}k]", style=color)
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
        height: auto;
        width: 100%;
        background: $surface;
        border-bottom: solid $border;
        padding: 0 1;
    }
    
    .spacer {
        width: 1fr;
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
            self._context_display.set_context(current_tokens, max_tokens)
    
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
