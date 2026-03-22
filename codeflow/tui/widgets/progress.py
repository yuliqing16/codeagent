"""Progress panel for displaying running and recent tool calls"""

import time
from textual.widgets import Static
from textual.containers import Vertical
from rich.text import Text
from rich.style import Style
from rich.table import Table


class ProgressPanel(Static):
    """A panel showing running tool calls and recent history"""
    
    DEFAULT_CSS = """
    ProgressPanel {
        height: auto;
        max-height: 15;
        margin: 0 1;
        padding: 0 1;
        background: $surface;
        border: solid $border;
    }
    
    ProgressPanel .section-title {
        text-style: bold;
        margin-bottom: 1;
    }
    
    ProgressPanel .running-item {
        color: #f0ad4e;
    }
    
    ProgressPanel .success-item {
        color: #5cb85c;
    }
    
    ProgressPanel .error-item {
        color: #d9534f;
    }
    
    ProgressPanel .empty-hint {
        color: #666666;
        text-style: italic;
    }
    """
    
    MAX_RECENT = 5
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # _running_tools: dict[call_id, (tool_name, start_time)]
        self._running_tools: dict[str, tuple[str, float]] = {}
        # _recent: list of dicts with call info
        self._recent: list[dict] = []
        # Content widget reference
        self._content_widget: Static | None = None
    
    def compose(self):
        """Compose the panel content"""
        self._content_widget = Static(self._build_display())
        yield self._content_widget
    
    def _build_display(self) -> Text:
        """Build Rich Text showing Running and Recent sections"""
        text = Text()
        
        # Running section
        text.append("Running:", style=Style(bold=True))
        text.append("\n")
        
        if self._running_tools:
            for call_id, (name, start_time) in self._running_tools.items():
                elapsed = time.time() - start_time
                text.append(f"  ⏳ {name}", style=Style(color="#f0ad4e"))
                text.append(f" ({elapsed:.1f}s)", style=Style(dim=True))
                text.append("\n")
        else:
            text.append("  ", style=Style(dim=True))
            text.append("(none)", style=Style(color="#666666", italic=True))
            text.append("\n")
        
        text.append("\n")
        
        # Recent section
        text.append("Recent:", style=Style(bold=True))
        text.append("\n")
        
        if self._recent:
            for item in reversed(self._recent):
                status_icon = "✓" if item["status"] == "success" else "✗"
                color = "#5cb85c" if item["status"] == "success" else "#d9534f"
                text.append(f"  {status_icon} {item['name']}", style=Style(color=color))
                text.append(f" ({item['elapsed_ms']:.1f}ms)", style=Style(dim=True))
                text.append("\n")
        else:
            text.append("  ", style=Style(dim=True))
            text.append("(none)", style=Style(color="#666666", italic=True))
            text.append("\n")
        
        return text
    
    def _refresh_display(self):
        """Update the content widget"""
        if self._content_widget:
            self._content_widget.update(self._build_display())
    
    def add_running(self, call_id: str, name: str):
        """Add a running tool call"""
        self._running_tools[call_id] = (name, time.time())
        self._refresh_display()
    
    def mark_done(self, call_id: str, result: str, elapsed_ms: float, is_error: bool = False):
        """Mark a tool call as complete and move to recent history"""
        if call_id not in self._running_tools:
            return
        
        name, _ = self._running_tools.pop(call_id)
        
        # Add to recent history
        self._recent.append({
            "call_id": call_id,
            "name": name,
            "result": result,
            "elapsed_ms": elapsed_ms,
            "status": "error" if is_error else "success"
        })
        
        # Limit recent history
        if len(self._recent) > self.MAX_RECENT:
            self._recent = self._recent[-self.MAX_RECENT:]
        
        self._refresh_display()
    
    def clear(self):
        """Clear both running and recent history"""
        self._running_tools.clear()
        self._recent.clear()
        self._refresh_display()
    
    def on_mount(self):
        """Set up interval timer for running time updates"""
        self.set_interval(0.5, self._tick)
    
    def _tick(self):
        """Periodic refresh callback for updating running times"""
        if self._running_tools:
            self._refresh_display()
