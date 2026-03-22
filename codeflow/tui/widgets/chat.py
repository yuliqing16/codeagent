"""Chat display widget"""

from textual.widgets import Static
from textual.containers import ScrollableContainer
from rich.text import Text
from rich.markdown import Markdown


class MessageWidget(Static):
    """A single message in the chat"""
    
    def __init__(self, role: str, content: str, **kwargs):
        super().__init__(**kwargs)
        self.role = role
        self.content = content
    
    def compose(self):
        role_icons = {"user": "👤", "assistant": "🤖", "system": "⚙️", "tool": "🔧"}
        icon = role_icons.get(self.role, "•")
        
        header = Text(f"{icon} {self.role.capitalize()}", style="bold")
        yield Static(header)
        yield Static(Markdown(self.content))


class ChatWidget(ScrollableContainer):
    """Chat history display"""
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._messages: list[tuple[str, str]] = []
    
    def add_message(self, role: str, content: str):
        """Add a message to the chat"""
        self._messages.append((role, content))
        msg_widget = MessageWidget(role, content)
        self.mount(msg_widget)
        self.scroll_end(animate=False)
    
    def clear(self):
        """Clear all messages"""
        self._messages.clear()
        for child in list(self.children):
            child.remove()
