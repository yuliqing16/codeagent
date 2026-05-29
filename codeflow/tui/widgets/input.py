"""Input widget for user messages with command completion"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from textual.css.query import NoMatches
from textual.events import Key
from textual.message import Message
from textual.containers import Vertical, Horizontal
from textual.reactive import reactive
from textual.widgets import Input, Static

from codeflow.collaboration import CollaborationMode
from codeflow.input_history import InputHistoryStore
from codeflow.tui.widgets.status_bar import StatusBarWidget

# Separator used when pasting multi-line text into the single-line input.
# Replaces newlines so that the pasted content stays on one line while
# still preserving a visual boundary between the original lines.
_PASTE_LINE_SEP = " ⏎ "


class InputMode(Enum):
    """Input mode types"""
    PROMPT = "prompt"    # Default: send to AI
    COMMAND = "command"  # Slash command
    SHELL = "shell"      # Shell command


@dataclass
class CompletionItem:
    """A selectable completion item."""

    value: str
    label: str
    description: str = ""
    category: str = ""
    source: str = ""


class UserInput(Input):
    """User input field with command completion support"""
    
    DEFAULT_CSS = """
    UserInput {
        margin: 0;
        border: none;
        background: transparent;
        color: #e6edf7;
        padding: 0;
    }

    UserInput:focus {
        border: none;
        background: transparent;
    }

    UserInput.prompt-mode {
        border: none;
    }

    UserInput.command-mode {
        border: none;
    }

    UserInput.shell-mode {
        border: none;
    }
    """

    current_mode: InputMode = reactive(InputMode.PROMPT)
    
    def __init__(self, history_store: Optional[InputHistoryStore] = None, **kwargs):
        super().__init__(**kwargs)
        self.add_class("prompt-mode")
        self.show_footer = True
        self._ignored_input_changed_events = 0
        self._history_store = history_store
        # Initialize history from persistent store if available
        if history_store is not None:
            self._history: dict[InputMode, list[str]] = {
                mode: history_store.get(mode.value) for mode in InputMode
            }
        else:
            self._history: dict[InputMode, list[str]] = {mode: [] for mode in InputMode}
        self._history_navigation_mode: InputMode | None = None
        self._history_navigation_index: int | None = None
        self._history_draft = ""
    
    class MessageSubmitted(Message):
        """Posted when user submits a regular message"""
        def __init__(self, text: str):
            super().__init__()
            self.text = text
    
    class CommandSubmitted(Message):
        """Posted when user submits a slash command"""
        def __init__(self, text: str):
            super().__init__()
            self.text = text
    
    class CompletionRequested(Message):
        """Posted when user requests command completion"""
        def __init__(self, text: str, cursor_position: int):
            super().__init__()
            self.text = text
            self.cursor_position = cursor_position
    
    class CompletionNavigate(Message):
        """Posted when user navigates completion list"""
        def __init__(self, direction: str):
            super().__init__()
            self.direction = direction  # "up" or "down"
    
    class CompletionSelect(Message):
        """Posted when user selects a completion item"""
        pass
    
    class CompletionCancel(Message):
        """Posted when user cancels completion"""
        pass
    
    class ShellSubmitted(Message):
        """Posted when user submits a shell command"""
        def __init__(self, command: str):
            super().__init__()
            self.command = command

    class ModeChanged(Message):
        """Posted when input mode changes so the tray can refresh its prefix"""
        def __init__(self, mode: InputMode):
            super().__init__()
            self.mode = mode
    
    def _get_mode_from_text(self, text: str) -> InputMode:
        """Determine input mode from text content"""
        if text.startswith("/"):
            return InputMode.COMMAND
        elif text.startswith("!"):
            return InputMode.SHELL
        else:
            return InputMode.PROMPT
    
    def get_prefix(self) -> str:
        """Get the prefix to display based on current mode"""
        if self.current_mode == InputMode.COMMAND:
            return "/"
        elif self.current_mode == InputMode.SHELL:
            return "!"
        else:
            return ">"
    
    def _update_mode_style(self):
        """Update CSS class based on current mode"""
        self.remove_class("prompt-mode")
        self.remove_class("command-mode")
        self.remove_class("shell-mode")
        
        if self.current_mode == InputMode.COMMAND:
            self.add_class("command-mode")
        elif self.current_mode == InputMode.SHELL:
            self.add_class("shell-mode")
        else:
            self.add_class("prompt-mode")

    def watch_current_mode(self, mode: InputMode):
        """Keep styling and tray prefix synchronized with current mode."""
        self._update_mode_style()
        if self.parent is not None:
            self.post_message(self.ModeChanged(mode))

    def _set_mode(self, mode: InputMode):
        """Set mode only when it actually changes."""
        if self.current_mode != mode:
            self._clear_history_navigation()
            self.current_mode = mode

    def _set_value_programmatically(
        self,
        value: str,
        cursor_position: int | None = None,
    ):
        """Update the input value without treating it as a user edit."""
        self._ignored_input_changed_events += 1
        self.value = value
        self.cursor_position = len(value) if cursor_position is None else min(cursor_position, len(value))

    def _set_value_without_prefix(self, value: str, cursor_position: int | None = None):
        """Normalize prefixed content without recursively reprocessing the change."""
        self._set_value_programmatically(value, cursor_position)

    def _clear_history_navigation(self):
        """Leave history navigation mode and forget the stored draft."""
        self._history_navigation_mode = None
        self._history_navigation_index = None
        self._history_draft = ""

    def _record_history_entry(self, text: str):
        """Store a submitted input entry for the current mode."""
        normalized_text = text.strip()
        if not normalized_text:
            return

        # Avoid duplicate consecutive entries
        entries = self._history[self.current_mode]
        if entries and entries[-1] == normalized_text:
            self._clear_history_navigation()
            return

        entries.append(normalized_text)

        # Persist to global history store
        if self._history_store is not None:
            self._history_store.record(self.current_mode.value, normalized_text)

        self._clear_history_navigation()

    def _apply_history_value(self, value: str):
        """Restore a history value into the input and keep completion out of the way."""
        self._set_value_programmatically(value)
        self.post_message(self.CompletionCancel())

    def _navigate_history(self, direction: str) -> bool:
        """Move through the history list for the active input mode."""
        entries = self._history[self.current_mode]
        if not entries:
            return False

        if self._history_navigation_mode != self.current_mode or self._history_navigation_index is None:
            if direction == "down":
                return False

            self._history_navigation_mode = self.current_mode
            self._history_navigation_index = len(entries) - 1
            self._history_draft = self.value
            self._apply_history_value(entries[self._history_navigation_index])
            return True

        if direction == "up":
            if self._history_navigation_index > 0:
                self._history_navigation_index -= 1
            self._apply_history_value(entries[self._history_navigation_index])
            return True

        if self._history_navigation_index < len(entries) - 1:
            self._history_navigation_index += 1
            self._apply_history_value(entries[self._history_navigation_index])
            return True

        draft = self._history_draft
        self._clear_history_navigation()
        self._apply_history_value(draft)
        return True

    def _completion_navigation_active(self) -> bool:
        """Whether arrow keys should control the command completer instead of history."""
        if self.current_mode != InputMode.COMMAND:
            return False

        try:
            completer = self.app.query_one("#command-completer", CommandCompleter)
        except (AttributeError, NoMatches):
            return False

        return completer.is_visible()

    def _normalize_prefixed_value(self) -> bool:
        """Convert pasted slash/bang-prefixed text into explicit mode + compact value."""
        if not self.value:
            return False

        if self.value.startswith("/"):
            self._set_mode(InputMode.COMMAND)
            self._set_value_without_prefix(self.value[1:], max(self.cursor_position - 1, 0))
            return True

        if self.value.startswith("!"):
            self._set_mode(InputMode.SHELL)
            self._set_value_without_prefix(self.value[1:], max(self.cursor_position - 1, 0))
            return True

        return False
    
    def on_input_submitted(self, event: Input.Submitted):
        """Handle Input.Submitted message from parent class"""
        submitted_text = self.value.strip()
        self.post_message(self.CompletionCancel())

        if self.current_mode == InputMode.SHELL:
            if submitted_text:
                self._record_history_entry(submitted_text)
                self.post_message(self.ShellSubmitted(submitted_text))
        elif self.current_mode == InputMode.COMMAND:
            if submitted_text:
                self._record_history_entry(submitted_text)
            command_text = f"/{submitted_text}" if submitted_text else "/"
            self.post_message(self.CommandSubmitted(command_text))
        elif submitted_text:
            self._record_history_entry(submitted_text)
            self.post_message(self.MessageSubmitted(self.value))

        if self.current_mode != InputMode.PROMPT or submitted_text:
            self._set_value_programmatically("")
            self.current_mode = InputMode.PROMPT  # Reset mode after submit
    
    def on_input_changed(self, event: Input.Changed):
        """Handle input changes for real-time completion and mode switching"""
        if self._ignored_input_changed_events:
            self._ignored_input_changed_events -= 1
            return

        if self._normalize_prefixed_value():
            return

        text = self.value
        cursor = self.cursor_position

        if self._history_navigation_mode is not None:
            self._clear_history_navigation()

        if self.current_mode == InputMode.PROMPT and not text:
            self._set_mode(InputMode.PROMPT)

        # Check if we're typing a command
        if self.current_mode == InputMode.COMMAND:
            self.post_message(self.CompletionRequested(text, cursor))
        else:
            # Not a command - hide completer
            self.post_message(self.CompletionCancel())
    
    def _on_paste(self, event):
        """Handle paste events.

        Textual's default Input._on_paste only keeps the first line.
        We join all lines with a visible separator so that multi-line
        paste content is not silently discarded.
        """
        if event.text:
            # Replace newlines with a visible line separator so multi-line
            # paste content remains usable in the single-line input.
            pasted = _PASTE_LINE_SEP.join(event.text.splitlines()) or event.text
            selection = self.selection
            if selection.is_empty:
                self.insert_text_at_cursor(pasted)
            else:
                self.replace(pasted, *selection)
        event.stop()

    def action_paste(self) -> None:
        """Paste from the system clipboard (falling back to Textual's internal one).

        Textual's built-in ``action_paste`` only reads from the in-process
        clipboard which is invisible to other applications.  We try the OS
        clipboard first so that ``Ctrl+V`` works with content copied outside
        the TUI.
        """
        text = self._read_system_clipboard() or self.app.clipboard
        if text:
            # Join multi-line content with a visible separator.
            text = _PASTE_LINE_SEP.join(text.splitlines()) or text
            start, end = self.selection
            self.replace(text, start, end)

    @staticmethod
    def _read_system_clipboard() -> str:
        """Attempt to read from the OS clipboard (Wayland / X11 / macOS)."""
        import subprocess
        for cmd in (
            ["pbpaste"],
            ["wl-paste", "--no-newline"],
            ["xclip", "-selection", "clipboard", "-o"],
            ["xsel", "--clipboard", "--output"],
        ):
            try:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if result.returncode == 0 and result.stdout:
                    return result.stdout
            except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
                continue
        return ""

    async def _on_key(self, event: Key) -> None:
        """Override Input._on_key to handle mode-specific keys and intercept Ctrl+D."""
        key = event.key
        character = event.character or ""
        completion_navigation_active = self._completion_navigation_active()

        # Ctrl+D: quit the app – don't let Input treat it as a printable char
        if key == "ctrl+d":
            return

        # ESC: clear input and reset to prompt mode
        if key == "escape":
            self._set_value_programmatically("")
            self.current_mode = InputMode.PROMPT
            self.post_message(self.CompletionCancel())
            # Let the event continue bubbling so App-level handlers also see it
            return

        # Switch compact prompt prefixes without inserting the mode character into input text.
        if not self.value and character in {"/", "!"}:
            self._set_mode(InputMode.COMMAND if character == "/" else InputMode.SHELL)
            if character == "/":
                self.post_message(self.CompletionRequested("", 0))
            else:
                self.post_message(self.CompletionCancel())
            event.prevent_default()
            event.stop()
            return

        # Backspace on an empty non-prompt mode returns to normal prompt mode.
        if key == "backspace" and not self.value and self.current_mode != InputMode.PROMPT:
            self.current_mode = InputMode.PROMPT
            self.post_message(self.CompletionCancel())
            event.prevent_default()
            event.stop()
            return

        # Command history keeps arrow ownership once navigation has started;
        # otherwise the open command palette would consume the next arrow key.
        if (
            key in {"up", "down"}
            and self.current_mode == InputMode.COMMAND
            and (
                not self.value
                or self._history_navigation_mode == InputMode.COMMAND
            )
            and self._navigate_history(key)
        ):
            event.prevent_default()
            event.stop()
            return

        # Navigation keys when completer might be active
        if key == "up" and completion_navigation_active:
            self.post_message(self.CompletionNavigate("up"))
            event.prevent_default()
            event.stop()
            return
        elif key == "down" and completion_navigation_active:
            self.post_message(self.CompletionNavigate("down"))
            event.prevent_default()
            event.stop()
            return
        elif key == "tab" and completion_navigation_active:
            # Tab to complete
            self.post_message(self.CompletionSelect())
            event.prevent_default()
            event.stop()
            return

        if key in {"up", "down"} and self._navigate_history(key):
            event.prevent_default()
            event.stop()
            return

        # Delegate all other keys (including printable chars) to Input._on_key
        await super()._on_key(event)
    
    def apply_completion(self, command_name: str):
        self._set_value_programmatically(f"{command_name} ", cursor_position=len(command_name) + 1)

    def apply_argument_completion(self, value: str):
        """Complete the current command argument token."""
        before_cursor = self.value[:self.cursor_position]
        after_cursor = self.value[self.cursor_position:]
        arg_start = before_cursor.rfind(" ") + 1
        prefix = before_cursor[:arg_start]
        new_value = f"{prefix}{value} {after_cursor.lstrip()}"
        self._set_value_programmatically(
            new_value,
            cursor_position=arg_start + len(value) + 1,
        )


class CommandCompleter(Static):
    """Dropdown command completion widget"""
    
    DEFAULT_CSS = """
    CommandCompleter {
        display: none;
        height: auto;
        max-height: 15;
        background: #111827;
        border: round #263244;
        padding: 1;
        margin-bottom: 1;
        overflow-y: auto;
    }
    
    CommandCompleter.visible {
        display: block;
    }
    
    CommandCompleter .selected {
        background: $accent 30%;
        text-style: bold;
    }
    """
    
    class Completed(Message):
        """Posted when a command is completed"""
        def __init__(self, command_name: str):
            super().__init__()
            self.command_name = command_name
    
    def __init__(self, command_registry, **kwargs):
        super().__init__(**kwargs)
        self.command_registry = command_registry
        self._commands: list = []
        self._items: list[CompletionItem] = []
        self._selected_index = 0
        self._filter = ""
        self._visible = False
        self._kind = "command"
    
    def show(self, filter_text: str = ""):
        """Show completer with optional filter"""
        self._kind = "command"
        self._filter = filter_text.lower()
        if self._filter:
            self._commands = self.command_registry.fuzzy_match(filter_text)
        else:
            self._commands = sorted(
                self.command_registry.list_commands(),
                key=lambda command: (command.spec.category, command.spec.name),
            )
        self._items = []
        
        if self._commands:
            self._selected_index = 0
            self._visible = True
            self.add_class("visible")
            self._update_content()
        else:
            self.hide()

    def show_arguments(self, items: list[CompletionItem], filter_text: str = ""):
        """Show argument completion candidates."""
        self._kind = "argument"
        self._filter = filter_text.lower()
        if self._filter:
            self._items = [
                item for item in items
                if item.value.lower().startswith(self._filter)
                or item.label.lower().startswith(self._filter)
            ]
        else:
            self._items = list(items)
        self._commands = []

        if self._items:
            self._selected_index = 0
            self._visible = True
            self.add_class("visible")
            self._update_content()
        else:
            self.hide()
    
    def hide(self):
        """Hide completer"""
        self._visible = False
        self.remove_class("visible")
        self._commands = []
        self._items = []
        self._selected_index = 0
    
    def is_visible(self) -> bool:
        """Check if completer is visible"""
        return self._visible
    
    def select_next(self):
        """Move selection down"""
        total = len(self._items) if self._kind == "argument" else len(self._commands)
        if total and self._visible:
            self._selected_index = (self._selected_index + 1) % total
            self._update_content()
    
    def select_prev(self):
        """Move selection up"""
        total = len(self._items) if self._kind == "argument" else len(self._commands)
        if total and self._visible:
            self._selected_index = (self._selected_index - 1) % total
            self._update_content()
    
    def get_selected(self) -> str | None:
        """Get selected command name"""
        if self._kind == "command" and self._commands and 0 <= self._selected_index < len(self._commands):
            return self._commands[self._selected_index].name
        if self._kind == "argument" and self._items and 0 <= self._selected_index < len(self._items):
            return self._items[self._selected_index].value
        return None

    def get_selected_kind(self) -> str:
        return self._kind
    
    def _update_content(self):
        """Update displayed content"""
        from rich.text import Text
        from rich.table import Table
        
        table = Table(show_header=False, show_edge=False, box=None, padding=(0, 1))
        
        if self._kind == "argument":
            for i, item in enumerate(self._items):
                is_selected = i == self._selected_index
                value_style = "bold cyan reverse" if is_selected else "cyan"
                meta_style = "bold white reverse" if is_selected else "dim"
                desc_style = "" if is_selected else "dim"
                category = Text(f"{item.category:<9}", style=meta_style)
                label = Text(item.label, style=value_style)
                desc = Text(f"  {item.description}", style=desc_style)
                source = Text(f" {item.source}" if item.source else "", style=meta_style)
                table.add_row(Text.assemble(category, label, desc, source))
            self.update(table)
            return

        for i, cmd in enumerate(self._commands):
            is_selected = i == self._selected_index
            spec = cmd.spec
            
            name_style = "bold cyan reverse" if is_selected else "cyan"
            meta_style = "bold white reverse" if is_selected else "dim"
            desc_style = "" if is_selected else "dim"

            hint = f" {spec.argument_hint}" if spec.argument_hint else ""
            alias = f" aliases: {', '.join(spec.aliases)}" if spec.aliases else ""
            source = f" {spec.source}" if spec.source != "builtin" else ""
            
            category = Text(f"{spec.category:<9}", style=meta_style)
            name = Text(f"/{spec.name}{hint}", style=name_style)
            desc = Text(f"  {spec.description}", style=desc_style)
            suffix = Text(f"{alias}{source}", style=meta_style)
            
            combined = Text.assemble(category, name, desc, suffix)
            table.add_row(combined)
        
        self.update(table)


class InputContainer(Vertical):
    """Container for input field and completer"""

    DEFAULT_CSS = """
    InputContainer {
        dock: bottom;
        height: auto;
        margin: 0 1 0 1;
        padding: 0;
        background: transparent;
        border: none;
    }

    InputContainer .input-prefix {
        width: 3;
        min-width: 3;
        height: 1;
        min-height: 1;
        color: #8fa8c7;
        background: transparent;
        content-align: center middle;
        text-style: bold;
        margin-right: 0;
    }

    InputContainer .input-prefix.command-mode {
        color: #79c7ff;
    }

    InputContainer .input-prefix.shell-mode {
        color: #f3c37a;
    }

    InputContainer .input-prefix.prompt-mode {
        color: #8fa8c7;
    }

    InputContainer .input-row {
        height: 3;
        min-height: 3;
        background: #101826;
        border: round #263244;
        padding: 0 1;
    }

    InputContainer UserInput {
        width: 1fr;
        height: 1;
        min-height: 1;
        background: transparent;
        border: none;
        padding: 0;
    }

    InputContainer .mode-hint {
        height: auto;
        min-height: 1;
        padding: 0 1;
        color: #64758b;
    }

    InputContainer Footer {
        background: transparent;
        border: none;
        height: 1;
        margin: 0;
        padding: 0 1;
        color: #627086;
        display: block;
    }
    
    InputContainer Footer:focus {
        display: block;
    }
    """

    def __init__(self, command_registry, history_store: Optional[InputHistoryStore] = None, **kwargs):
        super().__init__(**kwargs)
        self.command_registry = command_registry
        self._history_store = history_store
        self._prefix_widget: Static | None = None
        self._input_widget: UserInput | None = None
        self._mode_hint_widget: Static | None = None
        self._collaboration_mode = CollaborationMode.BUILD
        self.add_class("input-tray")

    def compose(self):
        from textual.widgets import Footer
        yield StatusBarWidget(id="status-bar")
        yield CommandCompleter(self.command_registry, id="command-completer")
        with Horizontal(classes="input-row"):
            self._input_widget = UserInput(history_store=self._history_store, placeholder="")
            self._prefix_widget = Static(self._input_widget.get_prefix(), classes="input-prefix")
            yield self._prefix_widget
            yield self._input_widget
        self._mode_hint_widget = Static(self._build_mode_hint_text(), classes="mode-hint")
        yield self._mode_hint_widget
        yield Footer()

    def _refresh_prefix(self):
        if self._prefix_widget and self._input_widget:
            self._prefix_widget.update(self._input_widget.get_prefix())
            self._prefix_widget.remove_class("prompt-mode")
            self._prefix_widget.remove_class("command-mode")
            self._prefix_widget.remove_class("shell-mode")
            self._prefix_widget.add_class(f"{self._input_widget.current_mode.value}-mode")
        self._refresh_mode_hint()

    def _build_mode_hint_text(self) -> str:
        input_label = "Prompt"
        if self._input_widget is not None:
            input_label = self._input_widget.current_mode.value.capitalize()
        model_name = ""
        try:
            app = self.app
            model_name = getattr(app.settings.model, "current_model", "") or ""
        except Exception:
            pass
        model_part = f" · {model_name}" if model_name else ""
        return f"{self._collaboration_mode.label} · {input_label} · Shift+Tab mode{model_part}"

    def _refresh_mode_hint(self):
        if self._mode_hint_widget is not None:
            self._mode_hint_widget.update(self._build_mode_hint_text())

    def set_collaboration_mode(self, mode: CollaborationMode):
        self._collaboration_mode = mode
        self._refresh_mode_hint()

    def get_mode_hint_text(self) -> str:
        return self._build_mode_hint_text()

    def on_input_changed(self, event: Input.Changed):
        self._refresh_prefix()

    def on_input_submitted(self, event: Input.Submitted):
        self._refresh_prefix()

    def on_user_input_mode_changed(self, event: UserInput.ModeChanged):
        self._refresh_prefix()
    
    def get_status_bar(self) -> StatusBarWidget:
        """Get status bar widget"""
        return self.query_one("#status-bar", StatusBarWidget)
