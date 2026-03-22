"""Input widget for user messages"""

from textual.widgets import Input
from textual.message import Message


class UserInput(Input):
    """User input field"""
    
    DEFAULT_CSS = """
    UserInput {
        dock: bottom;
        margin: 1;
    }
    """
    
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
    
    def on_input_submitted(self, event: Input.Submitted):
        """Handle Input.Submitted message from parent class"""
        if self.value.strip():
            if self.value.strip().startswith("/"):
                self.post_message(self.CommandSubmitted(self.value))
            else:
                self.post_message(self.MessageSubmitted(self.value))
            self.value = ""
