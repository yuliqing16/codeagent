"""Chat display widget"""

from textual.widgets import Static
from textual.containers import ScrollableContainer, Vertical
from rich.text import Text
from rich.markdown import Markdown
from rich.panel import Panel
from rich.style import Style
from codeflow.tui.widgets.progress_bar import ProgressBarWidget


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


class StreamingMessageWidget(Static):
    """A streaming message widget that updates in real-time"""
    
    DEFAULT_CSS = """
    StreamingMessageWidget {
        height: auto;
    }
    
    StreamingMessageWidget .thinking {
        color: #888888;
        background: #1a1a2e;
        text-style: italic;
        padding: 1;
        margin-top: 1;
        margin-bottom: 1;
    }
    
    StreamingMessageWidget .content {
        padding: 1;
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
    
    def compose(self):
        # Header with icon
        header = Text("🤖 Assistant", style="bold green")
        self._header_widget = Static(header)
        yield self._header_widget
        
        # Thinking panel (hidden initially)
        thinking_text = Text("", style="dim italic")
        self._thinking_widget = Static(thinking_text, classes="thinking")
        self._thinking_widget.display = False
        yield self._thinking_widget
        
        # Content area
        self._content_widget = Static("", classes="content")
        yield self._content_widget
    
    def update_thinking(self, text: str):
        """Update thinking content"""
        if self._finalized:
            return
        self._thinking_content = text
        if text:
            self._thinking_widget.display = True
            # Use a panel-like format for thinking
            panel_text = Text()
            panel_text.append("💭 Thinking...\n", style="bold dim")
            panel_text.append(text, style="dim italic")
            self._thinking_widget.update(panel_text)
    
    def update_content(self, text: str):
        """Update main content"""
        if self._finalized:
            return
        self._content = text
        if text:
            self._content_widget.update(Markdown(text))
    
    def append_thinking(self, chunk: str):
        """Append to thinking content"""
        self.update_thinking(self._thinking_content + chunk)
    
    def append_content(self, chunk: str):
        """Append to main content"""
        self.update_content(self._content + chunk)
    
    def finalize(self):
        """Finalize the message, hiding thinking if empty"""
        self._finalized = True
        if not self._thinking_content:
            self._thinking_widget.display = False
        # Update header to show completion
        header = Text("🤖 Assistant", style="bold green")
        if self._thinking_content:
            header.append(" ✓", style="green")
        self._header_widget.update(header)
    
    def get_thinking(self) -> str:
        """Get thinking content"""
        return self._thinking_content
    
    def get_content(self) -> str:
        """Get main content"""
        return self._content


class ChatWidget(ScrollableContainer):
    """Chat history display with integrated progress bar"""
    
    DEFAULT_CSS = """
    ChatWidget {
        layout: vertical;
    }
    
    #chat-messages {
        height: 1fr;
        overflow-y: auto;
    }
    
    #chat-progress {
        dock: bottom;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._messages: list[tuple[str, str]] = []
        self._streaming_widget: StreamingMessageWidget | None = None
        self._progress_bar: ProgressBarWidget | None = None
    
    def compose(self):
        """Compose chat widget with progress bar"""
        with Vertical(id="chat-messages"):
            yield Static("")  # Placeholder for messages
        yield ProgressBarWidget(id="chat-progress")
    
    def on_mount(self):
        """Store progress bar reference"""
        self._progress_bar = self.query_one("#chat-progress", ProgressBarWidget)
        # Hide initially
        self._progress_bar.stop()
    
    def add_message(self, role: str, content: str):
        """Add a message to the chat"""
        self._messages.append((role, content))
        msg_widget = MessageWidget(role, content)
        messages_container = self.query_one("#chat-messages")
        messages_container.mount(msg_widget)
        self.scroll_end(animate=False)
    
    def ensure_streaming(self) -> StreamingMessageWidget:
        """Get or create streaming widget"""
        if self._streaming_widget is None:
            self._streaming_widget = StreamingMessageWidget()
            messages_container = self.query_one("#chat-messages")
            messages_container.mount(self._streaming_widget)
            self.scroll_end(animate=False)
        return self._streaming_widget
    
    def get_streaming_widget(self) -> StreamingMessageWidget | None:
        """Get current streaming widget"""
        return self._streaming_widget
    
    def finish_streaming(self):
        """Finish current streaming message"""
        if self._streaming_widget:
            self._streaming_widget.finalize()
            # Save to messages
            content = self._streaming_widget.get_content()
            thinking = self._streaming_widget.get_thinking()
            if thinking:
                full_content = f"[Thinking]\n{thinking}\n\n[Response]\n{content}"
            else:
                full_content = content
            self._messages.append(("assistant", full_content))
            self._streaming_widget = None
            # Ensure we scroll to show the finalized message
            self.scroll_end(animate=False)
    
    def add_tool_call(self, widget: "ToolCallWidget"):
        """Add a tool call widget to the chat.
        
        Tool calls are appended after any finalized content,
        maintaining proper time ordering.
        """
        messages_container = self.query_one("#chat-messages")
        messages_container.mount(widget)
        self.scroll_end(animate=False)
    
    def get_progress_bar(self) -> ProgressBarWidget | None:
        """Get progress bar widget"""
        return self._progress_bar
    
    def clear(self):
        """Clear all messages"""
        self._messages.clear()
        self._streaming_widget = None
        messages_container = self.query_one("#chat-messages")
        for child in list(messages_container.children):
            child.remove()