"""Chat display widget"""

from textual.widgets import Static, Markdown
from textual.containers import ScrollableContainer, Vertical
from rich.text import Text
from rich.panel import Panel
from rich.style import Style


class MessageWidget(Static):
    """A single message in the chat"""
    
    DEFAULT_CSS = """
    MessageWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 0 1 1 1;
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
        margin-bottom: 1;
    }
    
    MessageWidget Markdown {
        margin: 0;
        padding: 0;
    }
    """
    
    def __init__(self, role: str, content: str, **kwargs):
        super().__init__(**kwargs)
        self.role = role
        self.content = content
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
        yield Markdown(self.content or "")


class StreamingMessageWidget(Static):
    """A streaming message widget that updates in real-time
    
    Performance optimization: Use plain text during streaming, render Markdown only on finalize.
    This avoids expensive Markdown re-parsing on every chunk.
    """
    
    DEFAULT_CSS = """
    StreamingMessageWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 0 1 1 1;
        background: #0d1117;
        border-left: thick #34537a;
    }
    
    StreamingMessageWidget .message-header {
        color: #dce6f5;
        text-style: bold;
        margin-bottom: 1;
    }
    
    StreamingMessageWidget .thinking {
        color: #95a2b5;
        background: #0f1723;
        text-style: italic;
        padding: 1;
        margin-top: 1;
        margin-bottom: 1;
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
        self._content_widget: Static | None = None  # Plain text during streaming
        self._header_widget: Static | None = None
        self._finalized = False
        self.add_class("message")
        self.add_class("assistant-message")
        self.add_class("streaming-message")
    
    def compose(self):
        # Header with icon
        header = Text("Assistant", style="bold")
        self._header_widget = Static(header, classes="message-header")
        yield self._header_widget
        
        # Thinking panel (hidden initially)
        thinking_text = Text("", style="dim italic")
        self._thinking_widget = Static(thinking_text, classes="thinking")
        self._thinking_widget.display = False
        yield self._thinking_widget
        
        # Content area - use plain Static for fast streaming updates
        self._content_widget = Static("", classes="streaming-content")
        yield self._content_widget
    
    def update_thinking(self, text: str):
        """Update thinking content"""
        if self._finalized:
            return
        self._thinking_content = text
        if text and self._thinking_widget is not None:
            self._thinking_widget.display = True
            # Use a panel-like format for thinking
            panel_text = Text()
            panel_text.append("💭 Thinking...\n", style="bold dim")
            panel_text.append(text, style="dim italic")
            self._thinking_widget.update(panel_text)
    
    def update_content(self, text: str):
        """Update main content with plain text (fast)"""
        if self._finalized:
            return
        self._content = text
        if text:
            # Plain text update - very fast
            self._content_widget.update(text)
    
    def append_thinking(self, chunk: str):
        """Append to thinking content"""
        self.update_thinking(self._thinking_content + chunk)
    
    def append_content(self, chunk: str):
        """Append to main content"""
        self.update_content(self._content + chunk)
    
    def finalize(self):
        """Finalize the message and render as Markdown (only once at the end)"""
        if self._finalized:
            return
        self._finalized = True
        
        # Replace plain text widget with Markdown widget (parse only once)
        if self._content:
            markdown_widget = Markdown(self._content)
            self._content_widget.remove()
            self.mount(markdown_widget)
        
        # Update thinking widget with final formatted version (if there's thinking content)
        if self._thinking_content:
            # Add a separator between thinking and content
            final_thinking = Text()
            final_thinking.append("思考过程\n", style="bold dim")
            final_thinking.append("─" * 40 + "\n", style="dim")
            final_thinking.append(self._thinking_content, style="dim italic")
            final_thinking.append("\n" + "─" * 40, style="dim")
            self._thinking_widget.update(final_thinking)
            self._thinking_widget.display = True
        else:
            self._thinking_widget.display = False
        
        # Update header to show completion
        header = Text("Assistant", style="bold")
        if self._thinking_content:
            header.append(" done", style="green")
        self._header_widget.update(header)
    
    def get_thinking(self) -> str:
        """Get thinking content"""
        return self._thinking_content
    
    def get_content(self) -> str:
        """Get main content"""
        return self._content


class ChatWidget(ScrollableContainer):
    """Chat history display"""
    
    DEFAULT_CSS = """
    ChatWidget {
        layout: vertical;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._messages: list[tuple[str, str]] = []
        self._streaming_widget: StreamingMessageWidget | None = None
    
    def compose(self):
        """Compose chat widget - no progress bar"""
        yield from []  # No static widgets to compose, messages are added dynamically
    
    def add_message(self, role: str, content: str):
        """Add a message to the chat"""
        self._messages.append((role, content))
        msg_widget = MessageWidget(role, content)
        self.mount(msg_widget)
        self.scroll_end(animate=False)
    
    def ensure_streaming(self) -> StreamingMessageWidget:
        """Get or create streaming widget"""
        if self._streaming_widget is None:
            self._streaming_widget = StreamingMessageWidget()
            self.mount(self._streaming_widget)
            self.scroll_end(animate=False)
        return self._streaming_widget
    
    def get_streaming_widget(self) -> StreamingMessageWidget | None:
        """Get current streaming widget"""
        return self._streaming_widget
    
    def finish_streaming(self):
        """Finish current streaming message"""
        if self._streaming_widget:
            self._streaming_widget.finalize()
            content = self._streaming_widget.get_content()
            thinking = self._streaming_widget.get_thinking()
            if thinking:
                full_content = f"[Thinking]\n{thinking}\n\n[Response]\n{content}"
            else:
                full_content = content
            self._messages.append(("assistant", full_content))
            self._streaming_widget = None
            self.scroll_end(animate=False)
    
    def add_tool_call(self, widget: "ToolCallWidget"):
        """Add a tool call widget to the chat"""
        self.mount(widget)
        self.scroll_end(animate=False)
    
    def clear(self):
        """Clear all messages"""
        self._messages.clear()
        self._streaming_widget = None
        for child in list(self.children):
            child.remove()
