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
        padding: 0;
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
    """Lightweight activity indicator"""
    
    DEFAULT_CSS = """
    ProgressDisplay {
        width: auto;
        content-align: right middle;
        padding: 0;
        background: transparent;
        border: none;
    }
    
    ProgressDisplay.hidden {
        display: none;
    }
    """
    
    STATUS_COLORS = {
        "thinking": "#4a9eff",
        "streaming": "#5cb85c",
        "tool_call": "#f0ad4e",
        "subagent": "#9b59b6",
    }
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._status = "idle"
        self._current_operation = ""
        self._start_time = 0
        self._frame_index = 0
        self._animation_handle = None
        self._content_widget = None
    
    def compose(self):
        self._content_widget = Static("")
        yield self._content_widget
    
    def _build_display(self) -> Text:
        """Build activity display"""
        if self._status == "idle":
            return Text("")
        
        elapsed = time.time() - self._start_time
        color = self.STATUS_COLORS.get(self._status, "#888888")
        frames = ["●", "◐", "◓", "◑", "◒"]
        marker = frames[self._frame_index % len(frames)]
        
        text = Text()
        text.append(marker, style=Style(color=color, bold=True))
        if self._current_operation:
            text.append(f" {self._current_operation}", style="bold #dce6f5")
        else:
            text.append(f" {self._status}", style="bold #dce6f5")
        text.append(f"  {elapsed:.1f}s", style="dim")
        
        return text
    
    def _tick(self):
        """Animation frame callback"""
        if self._status == "idle":
            return
        
        self._frame_index += 1
        
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def start(self, status: str, operation: str = ""):
        """Start progress animation"""
        if status not in self.STATUS_COLORS:
            return
        
        self._status = status
        self._current_operation = operation
        self._start_time = time.time()
        self._frame_index = 0
        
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


class VerificationDisplay(Static):
    """Compact verification status display."""

    DEFAULT_CSS = """
    VerificationDisplay {
        width: auto;
        content-align: left middle;
        padding: 0 1;
    }
    """

    STATUS_COLORS = {
        "passed": "green",
        "failed": "red",
        "timeout": "red",
        "error": "red",
        "not_run": "dim",
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._status = "not_run"
        self._refresh_display()

    def set_status(self, status: str):
        self._status = status or "not_run"
        self._refresh_display()

    def _refresh_display(self):
        try:
            self.update(self._format_display())
        except NoActiveAppError:
            pass

    def _format_display(self) -> Text:
        color = self.STATUS_COLORS.get(self._status, "yellow")
        text = Text()
        text.append("Verify: ", style="dim")
        text.append(self._status, style=f"bold {color}")
        return text


class StatusBarWidget(Horizontal):
    """Status bar combining context usage and progress"""
    
    DEFAULT_CSS = """
    StatusBarWidget {
        height: auto;
        width: 100%;
        background: transparent;
        border: none;
        padding: 0;
    }
    
    .spacer {
        width: 1fr;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._context_display: ContextUsageDisplay | None = None
        self._progress_display: ProgressDisplay | None = None
        self._verification_display: VerificationDisplay | None = None
        self._active_subagent_count: int = 0
        self._subagent_operation: str = ""
    
    def compose(self):
        self._context_display = ContextUsageDisplay()
        yield self._context_display
        self._verification_display = VerificationDisplay()
        yield self._verification_display
        yield Static(" ", classes="spacer")
        self._progress_display = ProgressDisplay()
        yield self._progress_display
    
    def update_context(self, current_tokens: int, max_tokens: int):
        """Update context usage display"""
        if self._context_display:
            self._context_display.set_context(current_tokens, max_tokens)

    def update_verification(self, status: str):
        """Update verification status display."""
        if self._verification_display:
            self._verification_display.set_status(status)
    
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
        self._active_subagent_count = 0
        self._subagent_operation = ""

    # ── SubAgent tracking ──────────────────────────────────────────────

    def on_subagent_started(self, description: str = ""):
        """Track a newly started subagent and update the status bar."""
        self._active_subagent_count += 1
        self._subagent_operation = description
        self._update_subagent_status()

    def on_subagent_completed(self):
        """Decrement active subagent count and update the status bar."""
        self._active_subagent_count = max(0, self._active_subagent_count - 1)
        if self._active_subagent_count == 0:
            self._subagent_operation = ""
        self._update_subagent_status()

    def on_subagent_progress(self, operation: str = ""):
        """Update the subagent operation description."""
        self._subagent_operation = operation
        self._update_subagent_status()

    def _update_subagent_status(self):
        """Refresh the status bar based on current subagent state."""
        if self._active_subagent_count > 0 and self._progress_display:
            label = self._subagent_label()
            if self._progress_display._status == "subagent":
                self._progress_display.update_operation(label)
            else:
                self._progress_display.start("subagent", label)
        elif self._active_subagent_count == 0 and self._progress_display:
            # No more active subagents – revert to thinking or stop
            if self._progress_display._status == "subagent":
                self._progress_display.update_status("thinking")
                self._progress_display.update_operation("Thinking...")

    def _subagent_label(self) -> str:
        """Build a label like 'SubAgent (2): explore codebase' or just 'SubAgent'"""
        count_part = f"({self._active_subagent_count})" if self._active_subagent_count > 1 else ""
        desc_part = f": {self._subagent_operation[:35]}" if self._subagent_operation else ""
        return f"SubAgent{count_part}{desc_part}"
