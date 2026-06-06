"""SubAgent card widget for chat message flow.

Renders a collapsible card in the chat stream that shows:
- A one-line summary while the subagent is running (type icon + description + status)
- Turn and tool-call progress as the subagent works
- A final summary when the subagent completes

This mirrors Codex's Task tool display: a compact card with an expandable
detail section for the subagent's internal activity.
"""

from __future__ import annotations

import time
from textual.widgets import Static
from textual.events import Click
from rich.text import Text
from rich.style import Style
from rich.table import Table


# ── Type icon mapping ─────────────────────────────────────────────────

TYPE_ICONS: dict[str, str] = {
    "general-purpose": "🤖",
    "explore": "🔍",
    "plan": "📋",
}

TYPE_LABELS: dict[str, str] = {
    "general-purpose": "Agent",
    "explore": "Explore",
    "plan": "Plan",
}

STATUS_ICONS: dict[str, str] = {
    "pending": "○",
    "running": "●",
    "completed": "✓",
    "error": "✗",
    "timeout": "⏱",
    "cancelled": "⊘",
    "max_turns_reached": "⚠",
}

STATUS_COLORS: dict[str, str] = {
    "pending": "#8b9bb0",
    "running": "#d6a84f",
    "completed": "#8fbf8f",
    "error": "#d9534f",
    "timeout": "#d9534f",
    "cancelled": "#8b9bb0",
    "max_turns_reached": "#f3c37a",
}


class SubAgentWidget(Static):
    """A card widget for displaying subagent activity in the chat flow.

    Shows a compact summary line and an expandable detail section.
    """

    DEFAULT_CSS = """
    SubAgentWidget {
        height: auto;
        margin: 0 0 0 0;
        padding: 0 1;
        background: #0f1720;
        border: round #2a3a52;
    }

    SubAgentWidget.running {
        border: round #3a5a82;
    }

    SubAgentWidget.completed {
        border: round #2f5d3f;
    }

    SubAgentWidget.error {
        border: round #5d2f2f;
    }

    SubAgentWidget .summary-line {
        height: auto;
        margin: 0;
        padding: 0;
    }

    SubAgentWidget .detail-section {
        height: auto;
        margin: 0;
        padding: 0 1;
        color: #8b9bb0;
        display: none;
    }

    SubAgentWidget.expanded .detail-section {
        display: block;
    }
    """

    MAX_DETAIL_LINES = 20

    def __init__(
        self,
        task_id: str,
        description: str = "",
        subagent_type: str = "general-purpose",
        max_turns: int = 3,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._task_id = task_id
        self._description = description
        self._subagent_type = subagent_type
        self._status = "pending"
        self._turn = 0
        self._max_turns = max_turns
        self._tool_calls_count = 0
        self._start_time = time.time()
        self._elapsed_ms = 0.0
        self._result_preview = ""
        self._error = ""
        self._files_read: list[str] = []
        self._files_changed: list[str] = []
        self._tool_log: list[str] = []
        self._tool_log_call_ids: list[str] = []
        self._tool_event_targets: dict[str, str] = {}
        self._streaming_text: str = ""
        self._streaming_turn: int = -1
        self._streaming_active: bool = False
        self._expanded = False

        self._summary_widget: Static | None = None
        self._detail_widget: Static | None = None

        self.add_class("subagent-event")

    @property
    def task_id(self) -> str:
        return self._task_id

    @property
    def subagent_status(self) -> str:
        return self._status

    def compose(self):
        self._summary_widget = Static(self._build_summary(), classes="summary-line")
        yield self._summary_widget
        self._detail_widget = Static("", classes="detail-section")
        yield self._detail_widget
        self.add_class("running")

    # ── Public update methods ─────────────────────────────────────────

    def update_status(self, status: str, **kwargs):
        """Update the subagent status and optional fields."""
        self._status = status
        if "turn" in kwargs:
            turn_val = kwargs["turn"]
            if turn_val != self._streaming_turn:
                self._streaming_turn = turn_val
                self._streaming_active = False
            self._turn = turn_val
        if "max_turns" in kwargs:
            self._max_turns = kwargs["max_turns"]
        if "tool_calls_count" in kwargs:
            self._tool_calls_count = kwargs["tool_calls_count"]
        if "result_preview" in kwargs:
            self._result_preview = kwargs["result_preview"]
        if "error" in kwargs:
            self._error = kwargs["error"]
        if "files_read" in kwargs:
            self._files_read = kwargs["files_read"]
        if "files_changed" in kwargs:
            self._files_changed = kwargs["files_changed"]
        if "elapsed_ms" in kwargs:
            self._elapsed_ms = kwargs["elapsed_ms"]

        if status in ("completed", "error", "timeout", "cancelled", "max_turns_reached"):
            self._elapsed_ms = (time.time() - self._start_time) * 1000
            self.remove_class("running")
            self.add_class(status)
            self._streaming_active = False

        self._refresh()

    def add_tool_event(
        self,
        name: str,
        call_id: str,
        target: str = "",
        is_error: bool = False,
        status: str = "success",
    ):
        """Record a tool call in the subagent's activity log."""
        self._streaming_active = False
        if target:
            self._tool_event_targets[call_id] = target
        target = target or self._tool_event_targets.get(call_id, "")
        line = self._format_tool_event(name, target, is_error=is_error, status=status)
        if call_id and call_id in self._tool_log_call_ids:
            index = self._tool_log_call_ids.index(call_id)
            self._tool_log[index] = line
        else:
            self._tool_log.append(line)
            self._tool_log_call_ids.append(call_id)
        if len(self._tool_log) > self.MAX_DETAIL_LINES:
            self._tool_log = self._tool_log[-self.MAX_DETAIL_LINES:]
            self._tool_log_call_ids = self._tool_log_call_ids[-self.MAX_DETAIL_LINES:]
        self._refresh()

    def _format_tool_event(
        self,
        name: str,
        target: str = "",
        is_error: bool = False,
        status: str = "success",
    ) -> str:
        if is_error or status == "error":
            icon = "✗"
        elif status == "running":
            icon = "●"
        else:
            icon = "✓"
        target_part = f" {target}" if target else ""
        return f"  {icon} {name}{target_part}"

    def add_content(self, content: str):
        """Append streaming content to the subagent's visible output."""
        if self._streaming_active:
            self._streaming_text = self._streaming_text + content
        else:
            self._streaming_active = True
            self._streaming_text = content
        self._refresh()

    def set_result(self, result: SubAgentResult):
        """Set the final result from the subagent."""
        self._status = "completed" if result.success else "error"
        self._tool_calls_count = result.tool_calls_count
        self._turn = result.turns_used
        self._files_read = result.files_read
        self._files_changed = result.files_changed
        if result.error:
            self._error = result.error
        if result.content:
            self._result_preview = result.content[:200] + ("..." if len(result.content) > 200 else "")
        self._elapsed_ms = (time.time() - self._start_time) * 1000
        self.remove_class("running")
        self.add_class("completed" if result.success else "error")
        self._refresh()

    # ── Expand/collapse ───────────────────────────────────────────────

    def expand(self):
        """Toggle detail visibility."""
        self._expanded = not self._expanded
        if self._expanded:
            self.add_class("expanded")
        else:
            self.remove_class("expanded")
        self._refresh()

    def on_click(self, event: Click):
        event.stop()
        self.expand()

    # ── Internal rendering ────────────────────────────────────────────

    def _type_icon(self) -> str:
        return TYPE_ICONS.get(self._subagent_type, "🤖")

    def _type_label(self) -> str:
        return TYPE_LABELS.get(self._subagent_type, "Agent")

    def _status_icon(self) -> str:
        return STATUS_ICONS.get(self._status, "•")

    def _status_color(self) -> str:
        return STATUS_COLORS.get(self._status, "#8b9bb0")

    def _build_summary(self) -> Text:
        text = Text()
        status_icon = self._status_icon()
        status_color = self._status_color()
        type_icon = self._type_icon()
        type_label = self._type_label()

        text.append(f"{status_icon} ", style=Style(color=status_color, bold=True))
        text.append(f"{type_icon} ", style="")
        text.append(type_label, style="bold #d7e8ff")

        if self._description:
            desc = self._description[:60]
            text.append(f": {desc}", style="#c9d6e6")

        if self._status == "running":
            elapsed = time.time() - self._start_time
            text.append(f"  turn {self._turn}/{self._max_turns}", style="#8b9bb0")
            text.append(f"  {elapsed:.1f}s", style="dim")
        elif self._status == "completed":
            text.append(f"  {self._elapsed_ms / 1000:.1f}s", style="#8b9bb0")
            text.append(f"  {self._tool_calls_count} tools", style="#8b9bb0")
            if self._result_preview:
                preview = self._result_preview[:80]
                text.append(f"\n  {preview}", style="#8b9bb0")
        elif self._status in ("error", "timeout"):
            text.append(f"  {self._error}", style="#d9534f")
        elif self._status == "cancelled":
            text.append("  cancelled", style="#8b9bb0")

        return text

    def _build_detail(self) -> Text:
        text = Text()
        text.append("─── Activity ───\n", style="dim #56647a")

        if self._streaming_text:
            text.append(f"  ▸ {self._streaming_text}\n", style="#8b9bb0")

        if self._tool_log:
            for line in self._tool_log:
                text.append(f"{line}\n", style="#8b9bb0")
        elif not self._streaming_text:
            text.append("(no tool activity)\n", style="dim #56647a")

        if self._files_read:
            text.append("\n─── Files Read ───\n", style="dim #56647a")
            for f in self._files_read[:5]:
                text.append(f"  {f}\n", style="#8b9bb0")
            if len(self._files_read) > 5:
                text.append(f"  ... +{len(self._files_read) - 5} more\n", style="dim #56647a")

        if self._files_changed:
            text.append("\n─── Files Changed ───\n", style="dim #56647a")
            for f in self._files_changed[:5]:
                text.append(f"  {f}\n", style="#c9d6e6")
            if len(self._files_changed) > 5:
                text.append(f"  ... +{len(self._files_changed) - 5} more\n", style="dim #56647a")

        if self._result_preview:
            text.append("\n─── Result ───\n", style="dim #56647a")
            text.append(f"  {self._result_preview}\n", style="#c9d6e6")

        return text

    def _refresh(self):
        if self._summary_widget is not None:
            self._summary_widget.update(self._build_summary())
        if self._detail_widget is not None:
            self._detail_widget.update(self._build_detail())


# Late import to avoid circular dependency at module level
from codeflow.agent.subagent.types import SubAgentResult
