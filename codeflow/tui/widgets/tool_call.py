"""Compact tool call display widget."""

from textual.containers import Vertical
from textual.widgets import Static
from textual.events import Click
from rich.text import Text
from rich.style import Style


class ToolCallWidget(Static):
    """A one-line widget displaying a tool call summary."""
    
    DEFAULT_CSS = """
    ToolCallWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 0 1;
        background: #0f172380;
        border: solid #2d5f8a;
    }

    ToolCallWidget.running {
        color: #d6a84f;
        border-left: thick #d6a84f;
    }

    ToolCallWidget.success {
        color: #8fbf8f;
        border-left: thick #8fbf8f;
    }

    ToolCallWidget.error {
        color: #d9534f;
        border-left: thick #d9534f;
    }

    ToolCallWidget .summary {
        color: #b0bfcf;
        height: auto;
        margin: 0;
        padding: 0;
    }

    ToolCallWidget .detail {
        background: #0f1723;
        border: none;
        color: #d6deeb;
        height: auto;
        margin: 1 0 0 0;
        padding: 0 1;
    }
    """
    
    MAX_DISPLAY_LINES = 10
    MAX_DISPLAY_CHARS = 500
    MAX_TARGET_CHARS = 96
    MAX_ERROR_CHARS = 120
    TARGET_ARG_KEYS = (
        "file_path",
        "path",
        "command",
        "pattern",
        "query",
        "url",
        "glob",
    )
    
    def __init__(
        self,
        call_id: str,
        tool_name: str,
        args: dict,
        **kwargs
    ):
        super().__init__(**kwargs)
        self._call_id = call_id
        self._tool_name = tool_name
        self._args = args
        self._status = "running"
        self._result = ""
        self._elapsed_ms = 0.0
        self._truncated = False
        self._summary_text = ""
        self._expanded = False
        self._detail_text = ""
        self._group: "ToolCallGroupWidget | None" = None
        self.add_class("tool-event")
        
        self._summary_widget: Static | None = None
        self._detail_widget: Static | None = None
        self._refresh_summary()
    
    @property
    def call_id(self) -> str:
        return self._call_id
    
    @property
    def tool_name(self) -> str:
        return self._tool_name
    
    @property
    def args(self) -> dict:
        return self._args
    
    @property
    def status(self) -> str:
        return self._status
    
    @property
    def result(self) -> str:
        return self._result
    
    @property
    def elapsed_ms(self) -> float:
        return self._elapsed_ms
    
    @property
    def truncated(self) -> bool:
        return self._truncated

    @property
    def summary_text(self) -> str:
        return self._summary_text

    @property
    def expanded(self) -> bool:
        return self._expanded

    @property
    def detail_text(self) -> str:
        return self._detail_text

    def attach_to_group(self, group: "ToolCallGroupWidget"):
        """Register the containing group so summary updates stay synchronized."""
        self._group = group
    
    def compose(self):
        self._summary_widget = Static(self._build_summary_line(), classes="summary")
        yield self._summary_widget
        self.add_class("running")
    
    def _format_target(self) -> str:
        """Return the most useful argument as a compact target."""
        if self._tool_name == "Agent":
            description = self._args.get("description")
            if description not in (None, ""):
                return self._truncate_inline(str(description), self.MAX_TARGET_CHARS)

        for key in self.TARGET_ARG_KEYS:
            if key in self._args and self._args[key] not in (None, ""):
                return self._truncate_inline(str(self._args[key]), self.MAX_TARGET_CHARS)

        todos = self._args.get("todos")
        if isinstance(todos, list):
            count = len(todos)
            return f"{count} todo" if count == 1 else f"{count} todos"

        if not self._args:
            return ""

        key, value = next(iter(self._args.items()))
        return self._truncate_inline(f"{key}={value!r}", self.MAX_TARGET_CHARS)

    def _result_summary(self, result: str) -> str:
        line_count = 0 if result == "" else len(result.split("\n"))
        char_count = len(result)
        line_label = "line" if line_count == 1 else "lines"
        char_label = "char" if char_count == 1 else "chars"
        return f"{line_count} {line_label}, {char_count} {char_label}"

    def _error_summary(self, result: str) -> str:
        first_line = result.strip().splitlines()[0] if result.strip() else "Error"
        return self._truncate_inline(first_line, self.MAX_ERROR_CHARS)

    def _truncate_inline(self, value: str, limit: int) -> str:
        single_line = " ".join(value.split())
        if len(single_line) <= limit:
            return single_line
        return single_line[: limit - 3].rstrip() + "..."

    def _build_summary_text(self) -> str:
        icons = {
            "running": "●",
            "success": "✓",
            "error": "✗",
        }
        icon = icons.get(self._status, "•")
        tool_name = self._tool_name
        if self._tool_name == "Agent":
            tool_name = "Agent (sync subagent)"
        target = self._format_target()
        target_part = f" {target}" if target else ""

        if self._status == "running":
            return f"{icon} {tool_name}{target_part} running"

        elapsed = f"{self._elapsed_ms:.1f}ms"
        if self._status == "error":
            return (
                f"{icon} {tool_name}{target_part} {elapsed} · "
                f"{self._error_summary(self._result)}"
            )

        return (
            f"{icon} {tool_name}{target_part} {elapsed} · "
            f"{self._result_summary(self._result)}"
        )

    def _build_summary_line(self) -> Text:
        styles = {
            "running": "#d6a84f",
            "success": "#8fbf8f",
            "error": "#d9534f",
        }
        return Text(
            self._summary_text,
            style=Style(color=styles.get(self._status, "#8b9bb0")),
        )

    def _refresh_summary(self):
        self._summary_text = self._build_summary_text()
        if self._summary_widget is not None:
            self._summary_widget.update(self._build_summary_line())
    
    def set_result(self, result: str, elapsed_ms: float, is_error: bool = False):
        """Set the tool call result"""
        self._result = result
        self._elapsed_ms = elapsed_ms
        self._status = "error" if is_error else "success"
        lines = [] if result == "" else result.split("\n")
        self._truncated = (
            len(lines) > self.MAX_DISPLAY_LINES
            or len(result) > self.MAX_DISPLAY_CHARS
        )
        
        # Update CSS classes
        self.remove_class("running")
        self.remove_class("success")
        self.remove_class("error")
        self.add_class(self._status)
        self._refresh_summary()
        if self._group is not None:
            self._group.refresh_summary()

    def expand(self):
        """Toggle full result visibility for the selected tool call."""
        self._expanded = not self._expanded
        self._detail_text = self._result if self._expanded else ""
        if self._expanded:
            if self._detail_widget is None and self.is_mounted:
                self._detail_widget = Static(
                    self._detail_text,
                    classes="detail",
                    markup=False,
                )
                self.mount(self._detail_widget)
            elif self._detail_widget is not None:
                self._detail_widget.display = True
                self._detail_widget.update(self._detail_text)
        elif self._detail_widget is not None:
            self._detail_widget.remove()
            self._detail_widget = None
        self._refresh_summary()

    def on_click(self, event: Click):
        event.stop()
        if self._status != "running":
            self.expand()


class ToolCallGroupWidget(Static):
    """A collapsible group for consecutive tool call events."""

    DEFAULT_CSS = """
    ToolCallGroupWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 0 1;
        background: #0f172380;
        border: solid #2d5f8a;
    }

    ToolCallGroupWidget.running {
        color: #d6a84f;
        border-left: thick #d6a84f;
    }

    ToolCallGroupWidget.success {
        color: #8fbf8f;
        border-left: thick #8fbf8f;
    }

    ToolCallGroupWidget.error {
        color: #d9534f;
        border-left: thick #d9534f;
    }

    ToolCallGroupWidget .tool-group-header {
        color: #b0bfcf;
        height: auto;
        margin: 0;
        padding: 0;
    }

    ToolCallGroupWidget .tool-group-body {
        height: auto;
        margin: 1 0 0 0;
        padding: 0;
    }

    ToolCallWidget.grouped {
        margin: 0;
        border: none;
        background: transparent;
    }
    """

    MAX_TOOL_NAMES = 3

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._tool_calls: list[ToolCallWidget] = []
        self._expanded = False
        self._summary_text = ""
        self._header_widget: Static | None = None
        self._body_widget: Vertical | None = None
        self.add_class("tool-event")
        self.add_class("tool-group")
        self.refresh_summary()

    @property
    def tool_calls(self) -> list[ToolCallWidget]:
        return self._tool_calls

    @property
    def expanded(self) -> bool:
        return self._expanded

    @property
    def summary_text(self) -> str:
        return self._summary_text

    @property
    def status(self) -> str:
        if any(widget.status == "running" for widget in self._tool_calls):
            return "running"
        if any(widget.status == "error" for widget in self._tool_calls):
            return "error"
        return "success" if self._tool_calls else "running"

    def compose(self):
        self._header_widget = Static(
            self._build_summary_line(),
            classes="tool-group-header",
        )
        yield self._header_widget

        self._body_widget = Vertical(*self._tool_calls, classes="tool-group-body")
        self._body_widget.display = self._expanded
        yield self._body_widget
        self._sync_status_class()

    def add_tool_call(self, widget: ToolCallWidget):
        """Append a tool event to this collapsed run."""
        widget.add_class("grouped")
        widget.attach_to_group(self)
        self._tool_calls.append(widget)
        if (
            self._body_widget is not None
            and self.is_mounted
            and widget.parent is None
        ):
            self._body_widget.mount(widget)
        self.refresh_summary()

    def refresh_summary(self):
        self._summary_text = self._build_summary_text()
        self._sync_status_class()
        if self._header_widget is not None:
            self._header_widget.update(self._build_summary_line())

    def toggle(self):
        self._expanded = not self._expanded
        if self._body_widget is not None:
            self._body_widget.display = self._expanded
        self.refresh_summary()

    def expand(self):
        if not self._expanded:
            self.toggle()

    def collapse(self):
        if self._expanded:
            self.toggle()

    def _build_summary_text(self) -> str:
        count = len(self._tool_calls)
        icon = "▾" if self._expanded else "▸"
        parts = [f"{icon} Tools {count}"]

        names = self._tool_name_summary()
        if names:
            parts.append(names)

        running_count = sum(
            1 for widget in self._tool_calls if widget.status == "running"
        )
        if running_count:
            parts.append(f"{running_count} running")
            return " · ".join(parts)

        error_count = sum(1 for widget in self._tool_calls if widget.status == "error")
        if error_count:
            label = "error" if error_count == 1 else "errors"
            parts.append(f"{error_count} {label}")

        parts.append(f"{self._elapsed_ms():.1f}ms")
        parts.append(self._result_summary())
        return " · ".join(parts)

    def _tool_name_summary(self) -> str:
        names = [self._display_tool_name(widget) for widget in self._tool_calls]
        if not names:
            return ""

        visible = names[: self.MAX_TOOL_NAMES]
        suffix = ""
        if len(names) > self.MAX_TOOL_NAMES:
            suffix = f" +{len(names) - self.MAX_TOOL_NAMES}"
        return ", ".join(visible) + suffix

    def _display_tool_name(self, widget: ToolCallWidget) -> str:
        if widget.tool_name == "Agent":
            return "Agent (sync subagent)"
        return widget.tool_name

    def _elapsed_ms(self) -> float:
        return sum(
            widget.elapsed_ms
            for widget in self._tool_calls
            if widget.status != "running"
        )

    def _result_summary(self) -> str:
        line_count = 0
        char_count = 0
        for widget in self._tool_calls:
            if widget.status == "running":
                continue
            result = widget.result
            char_count += len(result)
            if result:
                line_count += len(result.split("\n"))

        line_label = "line" if line_count == 1 else "lines"
        char_label = "char" if char_count == 1 else "chars"
        return f"{line_count} {line_label}, {char_count} {char_label}"

    def _build_summary_line(self) -> Text:
        styles = {
            "running": "#d6a84f",
            "success": "#8fbf8f",
            "error": "#d9534f",
        }
        return Text(
            self._summary_text,
            style=Style(color=styles.get(self.status, "#8b9bb0")),
        )

    def _sync_status_class(self):
        self.remove_class("running")
        self.remove_class("success")
        self.remove_class("error")
        self.add_class(self.status)

    def on_click(self, event: Click):
        event.stop()
        self.toggle()
