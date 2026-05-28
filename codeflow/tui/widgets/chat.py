"""Chat display widget."""

from dataclasses import dataclass
import re

from rich.text import Text
from textual.containers import ScrollableContainer
from textual.events import Key
from textual.message import Message
from textual.widgets import Input, Markdown, Static


PLAN_BLOCK_RE = re.compile(r"```plan\s*\n(.*?)\n```", re.DOTALL)
DECISION_BLOCK_RE = re.compile(r"```decision\s*\n(.*?)\n```", re.DOTALL)


@dataclass(slots=True)
class DecisionPrompt:
    """Structured decision prompt rendered as a selector widget."""

    title: str
    options: list[str]
    custom_option_label: str | None = None
    multiple: bool = False

    def all_options(self) -> list[str]:
        if self.custom_option_label:
            return [*self.options, self.custom_option_label]
        return list(self.options)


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
            options.append(value)
        elif key == "option_input":
            custom_option_label = value

    prose = DECISION_BLOCK_RE.sub("", content).strip()
    prompt = None
    if title and options:
        prompt = DecisionPrompt(
            title=title,
            options=options,
            custom_option_label=custom_option_label,
        )
    return _normalize_prose(prose), prompt


class MessageWidget(Static):
    """A single message in the chat."""

    DEFAULT_CSS = """
    MessageWidget {
        height: auto;
        margin: 0;
        padding: 0 1;
        background: transparent;
        border: none;
    }

    MessageWidget.assistant-message {
        background: #0d1117;
        border-left: thick #2f3f56;
    }

    MessageWidget.user-message {
        background: #111827;
        border-left: thick #34537a;
    }

    MessageWidget.system-message,
    MessageWidget.tool-message {
        background: #101722;
        border-left: thick #3d4b61;
    }

    MessageWidget .message-header {
        color: #90a0b7;
        text-style: bold;
        margin-bottom: 0;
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
        role_labels = {
            "user": "You",
            "assistant": "Assistant",
            "system": "System",
            "tool": "Tool",
        }
        label = role_labels.get(self.role, self.role.capitalize())

        header = Text(label, style="bold")
        yield Static(header, classes="message-header")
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
    """Selectable decision list with optional custom input."""

    DEFAULT_CSS = """
    DecisionSelectorWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 0 1;
        background: #101823;
        border: round #56647a;
    }

    DecisionSelectorWidget:focus {
        border: round #88b3df;
    }

    DecisionSelectorWidget .decision-title {
        color: #d9e8fa;
        text-style: bold;
        margin-bottom: 0;
    }

    DecisionSelectorWidget .decision-options {
        color: #aab6c7;
        margin-bottom: 0;
    }

    DecisionSelectorWidget Input {
        border: round #56647a;
        background: #0f1720;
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
        self._custom_input: Input | None = None

    def compose(self):
        yield Static(self.prompt.title, classes="decision-title")
        self._options_widget = Static("", classes="decision-options")
        yield self._options_widget
        self._custom_input = Input(placeholder="Enter custom option...")
        self._custom_input.display = False
        yield self._custom_input

    def on_mount(self):
        self._refresh_options()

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

    def _refresh_options(self):
        if self._options_widget is None:
            return
        if self.prompt.multiple:
            lines = ["Up/Down to move, Space to select, Enter to confirm"]
        else:
            lines = ["Up/Down to select, Enter to confirm"]
        for index, option in enumerate(self.all_options()):
            prefix = "›" if index == self.selected_index else " "
            if self.prompt.multiple:
                marker = "x" if index in self.selected_indices else " "
                lines.append(f"{prefix} [{marker}] {option}")
            else:
                lines.append(f"{prefix} {option}")
        self._options_widget.update("\n".join(lines))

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

    def _show_custom_input(self):
        if self._custom_input is None:
            return
        self._custom_input.display = True
        self._custom_input.value = ""
        self._custom_input.focus()

    def on_key(self, event: Key):
        if self._custom_input is not None and self._custom_input.display and self._custom_input.has_focus:
            return

        if event.key == "up":
            self.select_previous()
            event.prevent_default()
            return

        if event.key == "down":
            self.select_next()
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
        margin: 0;
        padding: 0 1;
        background: #0d1117;
        border-left: thick #34537a;
    }

    StreamingMessageWidget .message-header {
        color: #dce6f5;
        text-style: bold;
        margin-bottom: 0;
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
        if text and self._content_widget is not None:
            self._content_widget.update(Text(text))

    def append_thinking(self, chunk: str):
        self.update_thinking(self._thinking_content + chunk)

    def append_content(self, chunk: str):
        self.update_content(self._content + chunk)

    def finalize(self):
        if self._finalized:
            return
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

    def compose(self):
        yield from []

    def _mount_message_widget(self, role: str, content: str, thinking: str = ""):
        self.mount(MessageWidget(role, content, thinking=thinking))

    def _mount_assistant_response(self, content: str):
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
        self.mount(widget)
        self.scroll_end(animate=False)

    def add_subagent_card(self, widget: "SubAgentWidget"):
        """Mount a SubAgentWidget into the chat flow."""
        self.mount(widget)
        self.scroll_end(animate=False)

    def get_latest_plan_markdown(self) -> str | None:
        return self._latest_plan_markdown

    def dismiss_decision_prompt(self):
        if self._decision_widget is not None:
            if self._decision_widget.parent is not None:
                self._decision_widget.remove()
            self._decision_widget = None

    def clear(self):
        self._messages.clear()
        self._streaming_widget = None
        self._latest_plan_markdown = None
        self._plan_widget = None
        self._decision_widget = None
        for child in list(self.children):
            child.remove()
