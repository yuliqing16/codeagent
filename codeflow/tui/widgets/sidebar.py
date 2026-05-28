"""Tabbed agent sidebar for runtime context, files, activity, and skills."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from rich.text import Text
from textual.containers import Horizontal, VerticalScroll
from textual.events import Click
from textual.message import Message
from textual.widgets import Static

from codeflow.agent.context import ContextManager
from codeflow.collaboration import CollaborationMode
from codeflow.config.settings import Settings
from codeflow.model.client import OpenAIClient
from codeflow.stats import SessionStats
from codeflow.tools.file_ops import BaselineTracker, get_file_change_status
from codeflow.tools.verify import VerificationStatus
from codeflow.tui.widgets.preview import PreviewWidget


class SidebarTab(Enum):
    OVERVIEW = "overview"
    FILES = "files"
    ACTIVITY = "activity"
    SKILLS = "skills"

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(slots=True)
class FileSummary:
    path: str
    line_count: int
    token_count: int
    last_accessed: float = 0.0
    status: str = "untracked"


@dataclass(slots=True)
class ToolSummary:
    call_id: str
    name: str
    elapsed_ms: float
    is_error: bool = False
    target: str = ""
    result_preview: str = ""


@dataclass(slots=True)
class SkillSummary:
    name: str
    description: str = ""
    trigger_type: str = "manual"
    as_subagent: bool = False
    allowed_tool_count: int = 0


@dataclass(slots=True)
class SidebarState:
    current_tokens: int = 0
    max_tokens: int = 100000
    usage_percent: float = 0.0
    context_layers: dict[str, int] = field(default_factory=dict)
    model_name: str = ""
    base_url_host: str = ""
    api_key_configured: bool = False
    mode_label: str = "Build"
    message_count: int = 0
    loaded_file_count: int = 0
    project_doc_count: int = 0
    has_summary: bool = False
    warn_threshold: float = 0.80
    compress_threshold: float = 0.85
    should_warn: bool = False
    should_compress: bool = False
    overflow_message: str | None = None
    loaded_files: list[FileSummary] = field(default_factory=list)
    recent_tools: list[ToolSummary] = field(default_factory=list)
    running_tools: list[str] = field(default_factory=list)
    tool_call_count: int = 0
    failed_tool_calls: int = 0
    tool_success_rate: float = 100.0
    api_request_count: int = 0
    api_input_tokens: int = 0
    api_output_tokens: int = 0
    api_cached_input_tokens: int = 0
    verification_status: str = "not_run"
    verification_command: str = ""
    verification_elapsed_ms: float = 0.0
    skill_count: int = 0
    skills: list[SkillSummary] = field(default_factory=list)
    active_subagents: int = 0
    subagent_descriptions: list[str] = field(default_factory=list)


def _format_tokens(tokens: int) -> str:
    if tokens >= 1_000_000:
        return f"{tokens / 1_000_000:.1f}m"
    if tokens >= 1000:
        return f"{tokens / 1000:.0f}k"
    return str(tokens)


def _short_path(path: str, max_width: int = 32) -> str:
    if len(path) <= max_width:
        return path
    name = Path(path).name
    if len(name) + 3 <= max_width:
        return f"...{name}"
    return f"...{name[-max(1, max_width - 3):]}"


def _base_url_host(base_url: str) -> str:
    parsed = urlparse(base_url)
    return parsed.netloc or parsed.path or "unknown"


def _skill_summary(skill: Any) -> SkillSummary:
    config = getattr(skill, "config", None)
    return SkillSummary(
        name=getattr(skill, "name", ""),
        description=getattr(skill, "description", ""),
        trigger_type=getattr(config, "trigger_type", "manual"),
        as_subagent=bool(getattr(config, "as_subagent", False)),
        allowed_tool_count=len(getattr(config, "allowed_tools", []) or []),
    )


def build_sidebar_state(
    *,
    context: ContextManager,
    model_client: OpenAIClient,
    settings: Settings,
    skills: dict[str, Any],
    stats: SessionStats,
    collaboration_mode: CollaborationMode,
    running_tools: list[str] | None = None,
    verification_status: VerificationStatus | None = None,
    baseline: BaselineTracker | None = None,
    active_subagents: int = 0,
    subagent_descriptions: list[str] | None = None,
) -> SidebarState:
    """Build a pure sidebar state snapshot from app runtime objects."""
    current_tokens = context.count_rendered_tokens()
    max_tokens = settings.get_max_context_tokens()
    usage_percent = (current_tokens / max_tokens * 100) if max_tokens > 0 else 0.0

    layer_tokens = {
        "System": context.system_layer.count_tokens()
        + sum(len(context.system_layer.encode(item)) for item in context.system_overlays),
        "Project docs": context.project_docs_layer.count_tokens(),
        "Files": context.project_layer.count_tokens(),
        "Chat": context.conversation_layer.count_tokens(),
    }

    loaded_files = [
        FileSummary(
            path=file_context.path,
            line_count=len(file_context.content.splitlines()),
            token_count=len(context.system_layer.encode(file_context.to_context_string())),
            last_accessed=file_context.last_accessed,
            status=get_file_change_status(file_context.path, baseline=baseline),
        )
        for file_context in sorted(
            context.project_layer.files.values(),
            key=lambda item: item.last_accessed,
            reverse=True,
        )
    ]

    usage_totals = list(stats.model_usage.values())
    api_request_count = sum(usage.request_count for usage in usage_totals)
    api_input_tokens = sum(usage.input_tokens for usage in usage_totals)
    api_output_tokens = sum(usage.output_tokens for usage in usage_totals)
    api_cached_input_tokens = sum(usage.cached_input_tokens for usage in usage_totals)

    skill_summaries = sorted(
        (_skill_summary(skill) for skill in skills.values()),
        key=lambda item: item.name.lower(),
    )

    return SidebarState(
        current_tokens=current_tokens,
        max_tokens=max_tokens,
        usage_percent=usage_percent,
        context_layers=layer_tokens,
        model_name=model_client.current_model or settings.model.current_model,
        base_url_host=_base_url_host(settings.model.base_url or model_client.base_url),
        api_key_configured=bool(settings.model.api_key or model_client.api_key),
        mode_label=collaboration_mode.label,
        message_count=len(context.conversation_layer.messages),
        loaded_file_count=len(context.project_layer.files),
        project_doc_count=len(context.project_docs_layer.docs),
        has_summary=context.conversation_layer.summary is not None
        or context.conversation_layer.detailed_summary is not None,
        warn_threshold=context.warn_threshold,
        compress_threshold=context.compress_threshold,
        should_warn=context.should_warn_compression(),
        should_compress=context.should_compress(),
        overflow_message=context.last_overflow,
        loaded_files=loaded_files,
        recent_tools=[
            ToolSummary(
                call_id=tool.call_id,
                name=tool.name,
                elapsed_ms=tool.elapsed_ms,
                is_error=tool.is_error,
                target=tool.target,
                result_preview=tool.result.strip().splitlines()[0] if tool.result.strip() else "",
            )
            for tool in stats.tool_calls[-8:][::-1]
        ],
        running_tools=list(running_tools or []),
        tool_call_count=stats.tool_call_count,
        failed_tool_calls=stats.failed_tool_calls,
        tool_success_rate=stats.success_rate,
        api_request_count=api_request_count,
        api_input_tokens=api_input_tokens,
        api_output_tokens=api_output_tokens,
        api_cached_input_tokens=api_cached_input_tokens,
        verification_status=(
            verification_status.last_status if verification_status else "not_run"
        ),
        verification_command=(
            verification_status.last_command if verification_status else ""
        ),
        verification_elapsed_ms=(
            verification_status.last_elapsed_ms if verification_status else 0.0
        ),
        skill_count=len(skill_summaries),
        skills=skill_summaries,
        active_subagents=active_subagents,
        subagent_descriptions=list(subagent_descriptions or []),
    )


class SidebarTabButton(Static):
    """Clickable tab label."""

    can_focus = False

    DEFAULT_CSS = """
    SidebarTabButton {
        width: 1fr;
        height: 1;
        content-align: center middle;
        color: #7f8da3;
    }

    SidebarTabButton.active {
        color: #d7e8ff;
        text-style: bold;
        background: #172235;
    }
    """

    class Selected(Message):
        def __init__(self, tab: SidebarTab):
            super().__init__()
            self.tab = tab

    def __init__(self, tab: SidebarTab, **kwargs):
        super().__init__(tab.label, **kwargs)
        self.tab = tab

    def on_click(self, event: Click):
        event.stop()
        self.post_message(self.Selected(self.tab))


class AgentSidebarWidget(VerticalScroll):
    """Right-side tabbed sidebar for agent runtime information."""

    can_focus = False

    DEFAULT_CSS = """
    AgentSidebarWidget {
        height: 100%;
        overflow-y: auto;
        padding: 1;
        background: #111827;
    }

    AgentSidebarWidget .sidebar-title {
        height: 1;
        color: #e6edf7;
        text-style: bold;
        margin-bottom: 1;
    }

    AgentSidebarWidget .sidebar-tabs {
        height: 1;
        margin-bottom: 1;
        background: #0f1723;
    }

    AgentSidebarWidget .sidebar-body {
        height: auto;
        color: #c9d6e6;
        background: transparent;
        margin-bottom: 1;
    }

    AgentSidebarWidget PreviewWidget {
        height: auto;
        min-height: 12;
        padding: 0;
        background: transparent;
    }
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.active_tab = SidebarTab.OVERVIEW
        self.state = SidebarState()
        self._tab_buttons: dict[SidebarTab, SidebarTabButton] = {}
        self._body_widget = Static("", classes="sidebar-body")
        self._preview_widget = PreviewWidget()

    @property
    def current_file(self) -> str:
        return self._preview_widget.current_file

    def compose(self):
        yield Static("Agent", classes="sidebar-title")
        with Horizontal(classes="sidebar-tabs"):
            for tab in SidebarTab:
                button = SidebarTabButton(tab)
                self._tab_buttons[tab] = button
                yield button
        yield self._body_widget
        yield self._preview_widget

    def on_mount(self):
        self._refresh()

    def update_state(self, state: SidebarState):
        self.state = state
        self._refresh()

    def select_tab(self, tab: SidebarTab):
        self.active_tab = tab
        self._refresh()

    def show_file(self, path: str, content: str):
        self._preview_widget.show_file(path, content)
        self.select_tab(SidebarTab.FILES)

    def clear(self):
        self._preview_widget.clear()
        self.select_tab(SidebarTab.OVERVIEW)

    def on_sidebar_tab_button_selected(self, event: SidebarTabButton.Selected):
        self.select_tab(event.tab)

    def _refresh(self):
        if not self.is_mounted:
            return
        for tab, button in self._tab_buttons.items():
            if tab == self.active_tab:
                button.add_class("active")
            else:
                button.remove_class("active")

        self._body_widget.update(self._render_active_tab())
        self._preview_widget.display = self.active_tab == SidebarTab.FILES

    def _render_active_tab(self) -> Text:
        if self.active_tab == SidebarTab.FILES:
            return self._render_files()
        if self.active_tab == SidebarTab.ACTIVITY:
            return self._render_activity()
        if self.active_tab == SidebarTab.SKILLS:
            return self._render_skills()
        return self._render_overview()

    def _render_overview(self) -> Text:
        state = self.state
        text = Text()
        text.append("Context\n", style="bold #d7e8ff")
        text.append(
            f"{state.usage_percent:.0f}%  "
            f"{_format_tokens(state.current_tokens)} / {_format_tokens(state.max_tokens)}\n",
            style=self._usage_style(),
        )
        text.append(f"{self._usage_bar(state.usage_percent)}\n", style=self._usage_style())
        for name, tokens in state.context_layers.items():
            text.append(f"{name:<12}", style="#8b9bb0")
            text.append(f"{_format_tokens(tokens)}\n", style="#c9d6e6")

        text.append("\nModel\n", style="bold #d7e8ff")
        text.append("Name        ", style="#8b9bb0")
        text.append(f"{state.model_name or 'No model selected'}\n", style="#c9d6e6")
        text.append("Endpoint    ", style="#8b9bb0")
        text.append(f"{state.base_url_host or 'unknown'}\n", style="#c9d6e6")
        text.append("API key     ", style="#8b9bb0")
        text.append("configured\n" if state.api_key_configured else "missing\n", style="#8bd5a0" if state.api_key_configured else "#f87171")

        text.append("\nSession\n", style="bold #d7e8ff")
        text.append(f"Mode        {state.mode_label}\n", style="#c9d6e6")
        text.append(f"Messages    {state.message_count}\n", style="#c9d6e6")
        text.append(f"Files       {state.loaded_file_count}\n", style="#c9d6e6")
        text.append(f"Project docs {state.project_doc_count}\n", style="#c9d6e6")
        text.append(f"Summary     {'yes' if state.has_summary else 'no'}\n", style="#c9d6e6")

        if state.should_compress:
            text.append("\nHealth      auto-compress threshold reached\n", style="#f87171")
        elif state.should_warn:
            text.append("\nHealth      context warning threshold reached\n", style="#f3c37a")
        else:
            text.append("\nHealth      normal\n", style="#8bd5a0")
        if state.overflow_message:
            text.append(f"{state.overflow_message}\n", style="#f3c37a")

        text.append("\nVerification\n", style="bold #d7e8ff")
        verification_style = {
            "passed": "#8bd5a0",
            "failed": "#f87171",
            "timeout": "#f87171",
            "error": "#f87171",
            "not_run": "#8b9bb0",
        }.get(state.verification_status, "#f3c37a")
        text.append(f"Status      {state.verification_status}\n", style=verification_style)
        if state.verification_command:
            text.append("Command     ", style="#8b9bb0")
            text.append(f"{state.verification_command[:42]}\n", style="#c9d6e6")

        if state.active_subagents > 0:
            text.append("\nSubAgents\n", style="bold #d7e8ff")
            text.append(f"Active      {state.active_subagents}\n", style="#d6a84f")
            for desc in state.subagent_descriptions[:3]:
                text.append(f"  ● {desc[:36]}\n", style="#c9d6e6")

        return text

    def _render_files(self) -> Text:
        text = Text()
        text.append("Loaded Files\n", style="bold #d7e8ff")
        if not self.state.loaded_files:
            text.append("No loaded files\n", style="#8b9bb0")
            text.append(f"Project docs: {self.state.project_doc_count}\n", style="#8b9bb0")
            return text

        for file_summary in self.state.loaded_files[:8]:
            text.append(_short_path(file_summary.path), style="#c9d6e6")
            text.append(
                f"  {file_summary.status}  {file_summary.line_count} lines  {_format_tokens(file_summary.token_count)}\n",
                style="#8b9bb0",
            )
        return text

    def _render_activity(self) -> Text:
        text = Text()
        text.append("Running\n", style="bold #d7e8ff")
        if self.state.running_tools:
            for tool_name in self.state.running_tools:
                text.append(f"* {tool_name}\n", style="#f3c37a")
        else:
            text.append("No active tools\n", style="#8b9bb0")

        text.append("\nRecent Tools\n", style="bold #d7e8ff")
        if not self.state.recent_tools:
            text.append("No tool calls yet\n", style="#8b9bb0")
        for tool in self.state.recent_tools:
            status = "failed" if tool.is_error else "ok"
            style = "#f87171" if tool.is_error else "#8bd5a0"
            text.append(f"{tool.name:<12}", style="#c9d6e6")
            text.append(f"{tool.elapsed_ms:.1f}ms  ", style="#8b9bb0")
            text.append(f"{status}\n", style=style)
            if tool.target:
                text.append(f"  {_short_path(tool.target, 36)}\n", style="#8b9bb0")
            if tool.result_preview:
                text.append(f"  {tool.result_preview[:48]}\n", style="#8b9bb0")

        text.append("\nTotals\n", style="bold #d7e8ff")
        text.append(f"Tool calls  {self.state.tool_call_count}\n", style="#c9d6e6")
        text.append(f"Failures    {self.state.failed_tool_calls}\n", style="#c9d6e6")
        text.append(f"Success     {self.state.tool_success_rate:.0f}%\n", style="#c9d6e6")
        text.append(f"API calls   {self.state.api_request_count}\n", style="#c9d6e6")
        text.append(f"Verify      {self.state.verification_status}\n", style="#c9d6e6")
        text.append(
            f"Tokens      {_format_tokens(self.state.api_input_tokens)} in / "
            f"{_format_tokens(self.state.api_output_tokens)} out\n",
            style="#c9d6e6",
        )
        text.append(
            f"Cache hit   {_format_tokens(self.state.api_cached_input_tokens)} in\n",
            style="#c9d6e6",
        )
        return text

    def _render_skills(self) -> Text:
        text = Text()
        text.append(f"Skills  {self.state.skill_count}\n", style="bold #d7e8ff")
        if not self.state.skills:
            text.append("No skills loaded\n", style="#8b9bb0")
            return text

        for skill in self.state.skills:
            text.append(skill.name, style="bold #c9d6e6")
            mode = "subagent" if skill.as_subagent else "inline"
            text.append(
                f"  {skill.trigger_type}  {mode}  tools:{skill.allowed_tool_count}\n",
                style="#8b9bb0",
            )
            if skill.description:
                text.append(f"{skill.description[:72]}\n", style="#8b9bb0")
        return text

    def _usage_style(self) -> str:
        if self.state.usage_percent >= 90:
            return "#f87171"
        if self.state.usage_percent >= 70:
            return "#f3c37a"
        return "#8bd5a0"

    def _usage_bar(self, percent: float) -> str:
        width = 20
        filled = max(0, min(width, int(percent * width / 100)))
        return "[" + ("#" * filled) + ("-" * (width - filled)) + "]"
