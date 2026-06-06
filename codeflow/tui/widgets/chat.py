"""Chat display widget."""

from dataclasses import dataclass
import re

from rich.text import Text
from textual.containers import ScrollableContainer
from textual.events import Key
from textual.message import Message
from textual.widgets import Input, Markdown, Static

from codeflow.tui.widgets.tool_call import ToolCallGroupWidget


PLAN_BLOCK_RE = re.compile(r"```plan\s*\n(.*?)\n```", re.DOTALL)
DECISION_BLOCK_RE = re.compile(r"```decision\s*\n(.*?)\n```", re.DOTALL)


@dataclass(slots=True)
class DecisionOption:
    """A single option with label and optional description."""

    label: str
    description: str = ""


@dataclass(slots=True)
class DecisionPrompt:
    """Structured decision prompt rendered as a selector widget."""

    title: str
    options: list[str]
    descriptions: list[str] | None = None
    custom_option_label: str | None = None
    multiple: bool = False

    def all_options(self) -> list[str]:
        if self.custom_option_label:
            return [*self.options, self.custom_option_label]
        return list(self.options)

    def get_description(self, index: int) -> str:
        """Return the description for the option at *index* (empty string if none)."""
        if self.descriptions and index < len(self.descriptions):
            return self.descriptions[index]
        return ""


def _normalize_prose(content: str) -> str:
    lines = [line.rstrip() for line in content.strip().splitlines()]
    result = []
    prev_blank = False
    for line in lines:
        if not line.strip():
            if not prev_blank:
                result.append("")
            prev_blank = True
        else:
            result.append(line)
            prev_blank = False
    return "\n".join(result).strip()


def extract_plan_block(content: str) -> tuple[str, str | None]:
    """Split assistant prose from the latest fenced plan block."""
    matches = list(PLAN_BLOCK_RE.finditer(content))
    if not matches:
        return _normalize_prose(content), None

    plan = matches[-1].group(1).strip()
    prose = PLAN_BLOCK_RE.sub("", content).strip()
    return _normalize_prose(prose), plan


def extract_decision_prompt(content: str) -> tuple[str, DecisionPrompt | None]:
    """Split assistant prose from a fenced decision block."""
    matches = list(DECISION_BLOCK_RE.finditer(content))
    if not matches:
        return _normalize_prose(content), None

    block = matches[-1].group(1)
    title = ""
    options: list[str] = []
    descriptions: list[str] = []
    custom_option_label: str | None = None

    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if key == "title":
            title = value
        elif key == "option":
            # Support "option: label | description" format
            if " | " in value:
                label, _, desc = value.partition(" | ")
                options.append(label.strip())
                descriptions.append(desc.strip())
            else:
                options.append(value)
                descriptions.append("")
        elif key == "option_input":
            custom_option_label = value

    prose = DECISION_BLOCK_RE.sub("", content).strip()
    prompt = None
    if title and options:
        prompt = DecisionPrompt(
            title=title,
            options=options,
            descriptions=descriptions if any(descriptions) else None,
            custom_option_label=custom_option_label,
        )
    return _normalize_prose(prose), prompt


class MessageWidget(Static):
    """A single message in the chat."""

    DEFAULT_CSS = """
    MessageWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 0 1;
        background: transparent;
        border: none;
    }

    MessageWidget.user-message {
        background: transparent;
        border-left: thick #4da6ff;
    }

    MessageWidget.assistant-message {
        background: #0d1117;
        border: round #2d5f8a;
        margin: 0 1;
    }

    MessageWidget.system-message,
    MessageWidget.tool-message {
        color: #7d8a99;
        text-align: center;
    }

    MessageWidget .message-header {
        color: #6b7d91;
        text-style: bold;
        margin-bottom: 0;
        background: transparent;
    }

    MessageWidget .thinking {
        color: #95a2b5;
        background: #0f1723;
        text-style: italic;
        padding: 0 1;
        margin: 0;
    }

    MessageWidget Markdown {
        margin: 0;
        padding: 0;
    }

    MessageWidget .message-body {
        margin: 0;
        padding: 0;
    }
    """

    def __init__(self, role: str, content: str, thinking: str = "", **kwargs):
        super().__init__(**kwargs)
        self.role = role
        self.content = content
        self.thinking = thinking
        self.add_class("message")
        self.add_class(f"{role}-message")

    def compose(self):
        if self.role in {"system", "tool"}:
            yield Static(self.content or "", classes="message-body", markup=False)
            return
        if self.role == "assistant" and self.thinking:
            thinking_text = Text()
            thinking_text.append("思考过程\n", style="bold dim")
            thinking_text.append("─" * 40 + "\n", style="dim")
            thinking_text.append(self.thinking, style="dim italic")
            thinking_text.append("\n" + "─" * 40, style="dim")
            yield Static(thinking_text, classes="thinking")
        yield Markdown(self.content or "")


class PlanCardWidget(Static):
    """Dedicated widget for the latest plan block."""

    DEFAULT_CSS = """
    PlanCardWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 0 1;
        background: #0f1720;
        border: round #2f5d87;
    }

    PlanCardWidget .plan-header {
        color: #b8d8ff;
        text-style: bold;
        margin-bottom: 0;
    }

    PlanCardWidget Markdown {
        margin: 0;
        padding: 0;
    }

    PlanCardWidget .plan-tree {
        color: #d6deeb;
        margin: 0;
        padding: 0;
    }
    """

    def __init__(
        self,
        plan_markdown: str,
        title: str = "Current Plan",
        render_as_tree: bool = False,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.plan_markdown = plan_markdown
        self.title = title
        self.render_as_tree = render_as_tree
        self._content_widget: Markdown | Static | None = None

    def compose(self):
        yield Static(self.title, classes="plan-header")
        if self.render_as_tree:
            self._content_widget = Static(
                self.get_display_content(),
                classes="plan-tree",
            )
        else:
            self._content_widget = Markdown(self.get_display_content())
        yield self._content_widget

    def get_display_content(self) -> str:
        """Return the body content shown inside the card."""
        if not self.render_as_tree:
            return self.plan_markdown

        lines = self.plan_markdown.splitlines()
        if lines and lines[0].strip() == self.title.strip():
            lines = lines[1:]
        return "\n".join(lines).strip("\n") or "No active todos."

    def update_plan(self, plan_markdown: str):
        self.plan_markdown = plan_markdown
        if self._content_widget is not None:
            self._content_widget.update(self.get_display_content())


class DecisionSelectorWidget(Static):
    """Selectable decision list with optional custom input.

    Supports:
    - Up/Down arrow keys to navigate
    - Left/Right arrow keys as alternative navigation
    - Number keys (1-9) for direct selection
    - Space to toggle multi-select
    - Enter to confirm
    - Escape to cancel / return to options from custom input
    - Rich text rendering with visual highlight bar
    """

    DEFAULT_CSS = """
    DecisionSelectorWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 1 2;
        background: #101823;
        border: round #56647a;
    }

    DecisionSelectorWidget:focus {
        border: round #88b3df;
    }

    DecisionSelectorWidget .decision-title {
        color: #e0ecfa;
        text-style: bold;
        margin-bottom: 1;
    }

    DecisionSelectorWidget .decision-hint {
        color: #5a6f88;
        margin-bottom: 1;
    }

    DecisionSelectorWidget .decision-options {
        color: #aab6c7;
        margin-bottom: 0;
    }

    DecisionSelectorWidget .decision-description {
        color: #6b839e;
        margin: 0 0 1 4;
    }

    DecisionSelectorWidget Input {
        border: round #56647a;
        background: #0f1720;
        margin-top: 1;
    }
    """

    can_focus = True

    class Submitted(Message):
        """Posted when the user chooses a decision option."""

        def __init__(self, answer: str | list[str]):
            super().__init__()
            self.answer = answer

    def __init__(self, prompt: DecisionPrompt, **kwargs):
        super().__init__(**kwargs)
        self.prompt = prompt
        self.selected_index = 0
        self.selected_indices: set[int] = set()
        self._options_widget: Static | None = None
        self._desc_widget: Static | None = None
        self._custom_input: Input | None = None

    def compose(self):
        yield Static(self.prompt.title, classes="decision-title")
        if self.prompt.multiple:
            yield Static(
                "↑↓ navigate  space toggle  enter confirm",
                classes="decision-hint",
            )
        else:
            yield Static(
                "↑↓ navigate  enter confirm  1-9 select",
                classes="decision-hint",
            )
        self._options_widget = Static("", classes="decision-options")
        yield self._options_widget
        self._desc_widget = Static("", classes="decision-description")
        yield self._desc_widget
        self._custom_input = Input(placeholder="Enter custom option...")
        self._custom_input.display = False
        yield self._custom_input

    def on_mount(self):
        self._refresh_options()

    # ------------------------------------------------------------------
    # Option helpers
    # ------------------------------------------------------------------

    def all_options(self) -> list[str]:
        return self.prompt.all_options()

    def get_selected_option(self) -> str:
        return self.all_options()[self.selected_index]

    def is_custom_option_selected(self) -> bool:
        return (
            self.prompt.custom_option_label is not None
            and self.selected_index == len(self.all_options()) - 1
        )

    def select_next(self):
        self.selected_index = (self.selected_index + 1) % len(self.all_options())
        self._refresh_options()

    def select_previous(self):
        self.selected_index = (self.selected_index - 1) % len(self.all_options())
        self._refresh_options()

    def select_index(self, index: int):
        """Jump directly to *index* (0-based)."""
        if 0 <= index < len(self.all_options()):
            self.selected_index = index
            self._refresh_options()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _refresh_options(self):
        if self._options_widget is None:
            return

        text = Text()
        options = self.all_options()
        for index, option in enumerate(options):
            is_selected = index == self.selected_index

            # Indicator glyph
            if self.prompt.multiple:
                checked = index in self.selected_indices
                indicator = "[bold cyan]▣[/]" if checked else "[dim]□[/]"
            else:
                indicator = "[bold cyan]●[/]" if is_selected else "[dim]○[/]"

            # Number shortcut label (1-9, 0 for 10+)
            num_label = str((index + 1) % 10)

            if is_selected:
                # Highlighted line
                line = Text.from_markup(
                    f"  {indicator}  [bold white on #1f3050] {option} [/]"
                )
            else:
                line = Text.from_markup(
                    f"  {indicator}  [dim]{num_label}[/] {option}"
                )

            text.append_text(line)
            if index < len(options) - 1:
                text.append("\n")

        self._options_widget.update(text)

        # Update description panel for selected option
        if self._desc_widget is not None:
            desc = self.prompt.get_description(self.selected_index)
            if desc:
                self._desc_widget.update(f"  {desc}")
                self._desc_widget.display = True
            else:
                self._desc_widget.update("")
                self._desc_widget.display = False

    # ------------------------------------------------------------------
    # Multi-select helpers
    # ------------------------------------------------------------------

    def _toggle_selected(self):
        if self.is_custom_option_selected():
            self._show_custom_input()
            return
        if self.selected_index in self.selected_indices:
            self.selected_indices.remove(self.selected_index)
        else:
            self.selected_indices.add(self.selected_index)
        self._refresh_options()

    def _submit_multiple(self):
        answers = [
            option
            for index, option in enumerate(self.all_options())
            if index in self.selected_indices
            and not (
                self.prompt.custom_option_label is not None
                and index == len(self.all_options()) - 1
            )
        ]
        if self.is_custom_option_selected():
            self._show_custom_input()
            return
        if answers:
            self.post_message(self.Submitted(answers))

    # ------------------------------------------------------------------
    # Custom input
    # ------------------------------------------------------------------

    def _show_custom_input(self):
        if self._custom_input is None:
            return
        self._custom_input.display = True
        self._custom_input.value = ""
        self._custom_input.focus()

    # ------------------------------------------------------------------
    # Key handling
    # ------------------------------------------------------------------

    def on_key(self, event: Key):
        # When custom input is focused, only Escape returns to options
        if (
            self._custom_input is not None
            and self._custom_input.display
            and self._custom_input.has_focus
        ):
            if event.key == "escape":
                self._custom_input.display = False
                self.focus()
                event.prevent_default()
            return

        if event.key in ("up", "left"):
            self.select_previous()
            event.prevent_default()
            return

        if event.key in ("down", "right"):
            self.select_next()
            event.prevent_default()
            return

        # Number key shortcuts (1-9 → index 0-8)
        if event.character and event.character.isdigit():
            idx = int(event.character) - 1
            if idx < 0:
                idx = 9  # '0' maps to 10th item (index 9)
            if idx < len(self.all_options()):
                self.select_index(idx)
                if not self.prompt.multiple:
                    if self.is_custom_option_selected():
                        self._show_custom_input()
                    else:
                        self.post_message(self.Submitted(self.get_selected_option()))
                event.prevent_default()
            return

        if event.key == "space" and self.prompt.multiple:
            self._toggle_selected()
            event.prevent_default()
            return

        if event.key == "enter":
            if self.prompt.multiple:
                self._submit_multiple()
                event.prevent_default()
                return
            if self.is_custom_option_selected():
                self._show_custom_input()
            else:
                self.post_message(self.Submitted(self.get_selected_option()))
            event.prevent_default()

    def on_input_submitted(self, event: Input.Submitted):
        if self._custom_input is None or event.input is not self._custom_input:
            return

        answer = event.value.strip()
        if not answer:
            return
        if self.prompt.multiple:
            selected = [
                option
                for index, option in enumerate(self.all_options())
                if index in self.selected_indices
                and option != self.prompt.custom_option_label
            ]
            self.post_message(self.Submitted([*selected, answer]))
        else:
            self.post_message(self.Submitted(answer))


class StreamingMessageWidget(Static):
    """A streaming message widget that updates in real-time."""

    DEFAULT_CSS = """
    StreamingMessageWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 0 1;
        background: #0d1117;
        border: round #2d5f8a;
        margin: 0 1;
    }

    StreamingMessageWidget .message-header {
        color: #dce6f5;
        text-style: bold;
        margin-bottom: 0;
        background: transparent;
    }

    StreamingMessageWidget .thinking {
        color: #95a2b5;
        background: #0f1723;
        text-style: italic;
        padding: 0 1;
        margin: 0;
    }

    StreamingMessageWidget .streaming-content {
        margin: 0;
        padding: 0;
    }

    StreamingMessageWidget Markdown {
        margin: 0;
        padding: 0;
    }
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._thinking_content = ""
        self._content = ""
        self._pending_thinking_update = False
        self._pending_content_update = False
        self._thinking_widget: Static | None = None
        self._content_widget: Static | None = None
        self._header_widget: Static | None = None
        self._finalized = False
        self.add_class("message")
        self.add_class("assistant-message")
        self.add_class("streaming-message")

    def compose(self):
        header = Text("Assistant", style="bold")
        self._header_widget = Static(header, classes="message-header")
        yield self._header_widget

        thinking_text = Text("", style="dim italic")
        self._thinking_widget = Static(thinking_text, classes="thinking")
        self._thinking_widget.display = False
        yield self._thinking_widget

        self._content_widget = Static("", classes="streaming-content")
        yield self._content_widget

    def update_thinking(self, text: str):
        if self._finalized:
            return
        self._thinking_content = text
        self._pending_thinking_update = False
        if text and self._thinking_widget is not None:
            self._thinking_widget.display = True
            panel_text = Text()
            panel_text.append("💭 Thinking...\n", style="bold dim")
            panel_text.append(text, style="dim italic")
            self._thinking_widget.update(panel_text)

    def update_content(self, text: str):
        if self._finalized:
            return
        self._content = text
        self._pending_content_update = False
        if text and self._content_widget is not None:
            self._content_widget.update(Text(text))

    def append_thinking(self, chunk: str):
        if self._finalized:
            return
        self._thinking_content += chunk
        self._pending_thinking_update = True

    def append_content(self, chunk: str):
        if self._finalized:
            return
        self._content += chunk
        self._pending_content_update = True

    def flush_pending(self):
        """Render buffered streaming chunks in one UI update."""
        if self._finalized:
            return
        if self._pending_thinking_update:
            self.update_thinking(self._thinking_content)
        if self._pending_content_update:
            self.update_content(self._content)

    def finalize(self):
        if self._finalized:
            return
        self.flush_pending()
        self._finalized = True

        if self._content and self._content_widget is not None:
            markdown_widget = Markdown(self._content)
            self._content_widget.remove()
            self._content_widget = None
            self.mount(markdown_widget)

        if self._thinking_content and self._thinking_widget is not None:
            final_thinking = Text()
            final_thinking.append("思考过程\n", style="bold dim")
            final_thinking.append("─" * 40 + "\n", style="dim")
            final_thinking.append(self._thinking_content, style="dim italic")
            final_thinking.append("\n" + "─" * 40, style="dim")
            self._thinking_widget.update(final_thinking)
            self._thinking_widget.display = True
        elif self._thinking_widget is not None:
            self._thinking_widget.display = False

        if self._header_widget is not None:
            header = Text("Assistant", style="bold")
            if self._thinking_content:
                header.append(" done", style="green")
            self._header_widget.update(header)

    def get_thinking(self) -> str:
        return self._thinking_content

    def get_content(self) -> str:
        return self._content


class ChatWidget(ScrollableContainer):
    """Chat history display."""

    can_focus = False

    DEFAULT_CSS = """
    ChatWidget {
        layout: vertical;
    }
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._messages: list[tuple[str, str]] = []
        self._streaming_widget: StreamingMessageWidget | None = None
        self._latest_plan_markdown: str | None = None
        self._plan_widget: PlanCardWidget | None = None
        self._decision_widget: DecisionSelectorWidget | None = None
        self._active_tool_group: ToolCallGroupWidget | None = None

    def compose(self):
        yield from []

    def _mount_message_widget(self, role: str, content: str, thinking: str = ""):
        self._close_active_tool_group()
        self.mount(MessageWidget(role, content, thinking=thinking))

    def _mount_assistant_response(self, content: str):
        self._close_active_tool_group()
        prose, plan = extract_plan_block(content)
        prose, decision_prompt = extract_decision_prompt(prose)

        if prose:
            self._mount_message_widget("assistant", prose)
        elif plan is None and decision_prompt is None:
            self._mount_message_widget("assistant", content)

        if plan is not None:
            self.show_plan_update(plan)

        if decision_prompt is not None:
            self.dismiss_decision_prompt()
            self._decision_widget = DecisionSelectorWidget(decision_prompt)
            self.mount(self._decision_widget)
            self._decision_widget.focus()

    def show_plan_update(
        self,
        plan_markdown: str,
        title: str = "Current Plan",
        render_as_tree: bool = False,
    ):
        """Render the latest plan card, replacing any previous plan card."""
        self._close_active_tool_group()
        self._latest_plan_markdown = plan_markdown
        if self._plan_widget is not None and self._plan_widget.parent is not None:
            self._plan_widget.remove()
        self._plan_widget = PlanCardWidget(
            plan_markdown,
            title=title,
            render_as_tree=render_as_tree,
        )
        self.mount(self._plan_widget)
        self.scroll_end(animate=False)

    def show_decision_prompt(self, prompt: DecisionPrompt):
        """Render a decision prompt without adding an assistant transcript message."""
        self._close_active_tool_group()
        self.dismiss_decision_prompt()
        self._decision_widget = DecisionSelectorWidget(prompt)
        self.mount(self._decision_widget)
        self._decision_widget.focus()
        self.scroll_end(animate=False)

    def add_message(self, role: str, content: str):
        self._messages.append((role, content))
        if role == "assistant":
            self._mount_assistant_response(content)
        else:
            self._mount_message_widget(role, content)
        self.scroll_end(animate=False)

    def ensure_streaming(self) -> StreamingMessageWidget:
        self._close_active_tool_group()
        if self._streaming_widget is None:
            self._streaming_widget = StreamingMessageWidget()
            self.mount(self._streaming_widget)
            self.scroll_end(animate=False)
        return self._streaming_widget

    def get_streaming_widget(self) -> StreamingMessageWidget | None:
        return self._streaming_widget

    def finish_streaming(self):
        if self._streaming_widget is None:
            return

        streaming_widget = self._streaming_widget
        streaming_widget.finalize()
        content = streaming_widget.get_content()
        thinking = streaming_widget.get_thinking()
        if thinking:
            full_content = f"[Thinking]\n{thinking}\n\n[Response]\n{content}"
        else:
            full_content = content
        if PLAN_BLOCK_RE.search(content) or DECISION_BLOCK_RE.search(content):
            streaming_widget.remove()
            self._mount_assistant_response(content)
        else:
            streaming_widget.remove()
            self._mount_message_widget("assistant", content, thinking=thinking)
            self._messages.append(("assistant", full_content))
        self._streaming_widget = None
        self.scroll_end(animate=False)

    def add_tool_call(self, widget: "ToolCallWidget"):
        if self._active_tool_group is None:
            self._active_tool_group = ToolCallGroupWidget()
            self._active_tool_group.add_tool_call(widget)
            self.mount(self._active_tool_group)
        else:
            self._active_tool_group.add_tool_call(widget)
        self.scroll_end(animate=False)

    def add_subagent_card(self, widget: "SubAgentWidget"):
        """Mount a SubAgentWidget into the chat flow."""
        self._close_active_tool_group()
        self.mount(widget)
        self.scroll_end(animate=False)

    def get_latest_plan_markdown(self) -> str | None:
        return self._latest_plan_markdown

    def dismiss_decision_prompt(self):
        if self._decision_widget is not None:
            if self._decision_widget.parent is not None:
                self._decision_widget.remove()
            self._decision_widget = None

    def _close_active_tool_group(self):
        self._active_tool_group = None

    def clear(self):
        self._messages.clear()
        self._streaming_widget = None
        self._latest_plan_markdown = None
        self._plan_widget = None
        self._decision_widget = None
        self._active_tool_group = None
        for child in list(self.children):
            child.remove()
