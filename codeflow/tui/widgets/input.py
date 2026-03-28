"""Input widget for user messages with command completion"""

from enum import Enum

from textual.widgets import Input, Static
from textual.message import Message
from textual.containers import Vertical, Horizontal
from textual.reactive import reactive

from codeflow.tui.widgets.status_bar import StatusBarWidget


class InputMode(Enum):
    """Input mode types"""
    PROMPT = "prompt"    # Default: send to AI
    COMMAND = "command"  # Slash command
    SHELL = "shell"      # Shell command


class UserInput(Input):
    """User input field with command completion support"""
    
    DEFAULT_CSS = """
    UserInput {
        margin: 0;
        border: none;
        background: transparent;
        color: #e6edf7;
        padding: 0 1;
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
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.add_class("prompt-mode")
        self.show_footer = True
    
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
            return "Cmd"
        elif self.current_mode == InputMode.SHELL:
            return "Sh"
        else:
            return "Ask"
    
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
    
    def on_input_submitted(self, event: Input.Submitted):
        """Handle Input.Submitted message from parent class"""
        if self.value.strip():
            if self.current_mode == InputMode.SHELL:
                # Shell command: remove ! prefix and submit
                command = self.value.strip()[1:].strip()  # Remove ! and extra spaces
                self.post_message(self.ShellSubmitted(command))
            elif self.current_mode == InputMode.COMMAND:
                self.post_message(self.CommandSubmitted(self.value))
            else:
                self.post_message(self.MessageSubmitted(self.value))
            self.value = ""
            self.current_mode = InputMode.PROMPT  # Reset mode after submit
    
    def on_input_changed(self, event: Input.Changed):
        """Handle input changes for real-time completion and mode switching"""
        text = self.value
        cursor = self.cursor_position
        
        # Update mode based on first character
        self.current_mode = self._get_mode_from_text(text)
        
        # Check if we're typing a command
        if self.current_mode == InputMode.COMMAND:
            # Find the command part (before space)
            before_cursor = text[:cursor]
            if " " not in before_cursor:
                # Still typing command name - request completion
                self.post_message(self.CompletionRequested(text, cursor))
            else:
                # Command complete, typing args - hide completer
                self.post_message(self.CompletionCancel())
        else:
            # Not a command - hide completer
            self.post_message(self.CompletionCancel())
        
        # Update visual style
        self._update_mode_style()
    
    def on_key(self, event):
        """Handle key events for completion navigation and mode reset"""
        key = event.key
        command_name_in_progress = (
            self.current_mode == InputMode.COMMAND
            and self.value.startswith("/")
            and " " not in self.value[:self.cursor_position]
        )
        
        # ESC: clear input and reset to prompt mode
        if key == "escape":
            self.value = ""
            self.current_mode = InputMode.PROMPT
            self.post_message(self.CompletionCancel())
            return False  # Don't prevent default, let parent handle too
        
        # Navigation keys when completer might be active
        if key == "up" and command_name_in_progress:
            self.post_message(self.CompletionNavigate("up"))
            event.prevent_default()
            return True
        elif key == "down" and command_name_in_progress:
            self.post_message(self.CompletionNavigate("down"))
            event.prevent_default()
            return True
        elif key == "tab" and command_name_in_progress:
            # Tab to complete
            self.post_message(self.CompletionSelect())
            event.prevent_default()
            return True
        
        return False
    
    def apply_completion(self, command_name: str):
        """Apply selected completion"""
        self.value = f"/{command_name} "
        self.cursor_position = len(self.value)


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
        self._selected_index = 0
        self._filter = ""
        self._visible = False
    
    def show(self, filter_text: str = ""):
        """Show completer with optional filter"""
        self._filter = filter_text.lower()
        if self._filter:
            self._commands = self.command_registry.fuzzy_match(filter_text)
        else:
            self._commands = self.command_registry.list_commands()
        
        if self._commands:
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
        self._selected_index = 0
    
    def is_visible(self) -> bool:
        """Check if completer is visible"""
        return self._visible
    
    def select_next(self):
        """Move selection down"""
        if self._commands and self._visible:
            self._selected_index = (self._selected_index + 1) % len(self._commands)
            self._update_content()
    
    def select_prev(self):
        """Move selection up"""
        if self._commands and self._visible:
            self._selected_index = (self._selected_index - 1) % len(self._commands)
            self._update_content()
    
    def get_selected(self) -> str | None:
        """Get selected command name"""
        if self._commands and 0 <= self._selected_index < len(self._commands):
            return self._commands[self._selected_index].name
        return None
    
    def _update_content(self):
        """Update displayed content"""
        from rich.text import Text
        from rich.table import Table
        
        table = Table(show_header=False, show_edge=False, box=None, padding=(0, 1))
        
        for i, cmd in enumerate(self._commands):
            is_selected = i == self._selected_index
            
            # Format: /command  description
            name_style = "bold cyan reverse" if is_selected else "cyan"
            desc_style = "" if is_selected else "dim"
            
            name = Text(f"/{cmd.name}", style=name_style)
            desc = Text(f"  {cmd.description}", style=desc_style)
            
            combined = Text.assemble(name, desc)
            table.add_row(combined)
        
        self.update(table)


class InputContainer(Vertical):
    """Container for input field and completer"""

    DEFAULT_CSS = """
    InputContainer {
        dock: bottom;
        height: auto;
        margin: 1 1 1 1;
        padding: 0;
        background: transparent;
        border: none;
    }

    InputContainer .input-prefix {
        width: 7;
        min-width: 7;
        color: #dce6f5;
        background: #182233;
        content-align: center middle;
        text-style: bold;
        border: round #2a3a52;
        margin-right: 1;
    }

    InputContainer .input-row {
        height: auto;
        background: #101826;
        border: round #263244;
        padding: 1;
    }

    InputContainer UserInput {
        width: 1fr;
        background: transparent;
        border: none;
    }

    InputContainer Footer {
        background: transparent;
        border: none;
        height: 1;
        margin: 0;
        padding: 0 1;
        display: block;
    }
    
    InputContainer Footer:focus {
        display: block;
    }
    """

    def __init__(self, command_registry, **kwargs):
        super().__init__(**kwargs)
        self.command_registry = command_registry
        self._prefix_widget: Static | None = None
        self._input_widget: UserInput | None = None
        self.add_class("input-tray")

    def compose(self):
        from textual.widgets import Footer
        yield StatusBarWidget(id="status-bar")
        yield CommandCompleter(self.command_registry, id="command-completer")
        with Horizontal(classes="input-row"):
            self._input_widget = UserInput(placeholder="")
            self._prefix_widget = Static(self._input_widget.get_prefix(), classes="input-prefix")
            yield self._prefix_widget
            yield self._input_widget
        yield Footer()

    def _refresh_prefix(self):
        if self._prefix_widget and self._input_widget:
            self._prefix_widget.update(self._input_widget.get_prefix())

    def on_input_changed(self, event: Input.Changed):
        self._refresh_prefix()

    def on_input_submitted(self, event: Input.Submitted):
        self._refresh_prefix()
    
    def get_status_bar(self) -> StatusBarWidget:
        """Get status bar widget"""
        return self.query_one("#status-bar", StatusBarWidget)
