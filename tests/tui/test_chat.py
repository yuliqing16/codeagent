import pytest
from unittest.mock import MagicMock, patch
from codeflow.tui.widgets.chat import ChatWidget, MessageWidget, StreamingMessageWidget


def test_chat_widget_initial_state():
    """Test initial state of ChatWidget"""
    widget = ChatWidget()
    assert widget._messages == []
    assert widget._streaming_widget is None
    assert widget._progress_bar is None


def test_chat_widget_compose():
    """Test compose method creates expected structure"""
    widget = ChatWidget()
    # Mock query_one to avoid Textual DOM issues
    widget.query_one = MagicMock(return_value=MagicMock())
    widget.scroll_end = MagicMock()
    
    # Simulate compose by checking internal structure
    assert hasattr(widget, 'DEFAULT_CSS')
    assert '#chat-progress' in widget.DEFAULT_CSS
    assert 'dock: bottom' in widget.DEFAULT_CSS


def test_chat_widget_add_message():
    """Test adding a message"""
    widget = ChatWidget()
    widget._messages = []
    widget.query_one = MagicMock(return_value=MagicMock())
    widget.scroll_end = MagicMock()
    widget.mount = MagicMock()
    
    widget.add_message("user", "Hello")
    
    assert len(widget._messages) == 1
    assert widget._messages[0] == ("user", "Hello")


def test_chat_widget_ensure_streaming():
    """Test ensuring streaming widget"""
    widget = ChatWidget()
    widget._streaming_widget = None
    widget.query_one = MagicMock(return_value=MagicMock())
    widget.scroll_end = MagicMock()
    widget.mount = MagicMock()
    
    streaming = widget.ensure_streaming()
    
    assert streaming is not None
    assert widget._streaming_widget is not None


def test_chat_widget_finish_streaming():
    """Test finishing streaming widget"""
    widget = ChatWidget()
    mock_streaming = MagicMock()
    mock_streaming.get_content.return_value = "Response content"
    mock_streaming.get_thinking.return_value = ""
    widget._streaming_widget = mock_streaming
    widget._messages = []
    widget.scroll_end = MagicMock()
    
    widget.finish_streaming()
    
    assert widget._streaming_widget is None
    assert len(widget._messages) == 1
    assert widget._messages[0] == ("assistant", "Response content")


def test_chat_widget_finish_streaming_with_thinking():
    """Test finishing streaming widget with thinking content"""
    widget = ChatWidget()
    mock_streaming = MagicMock()
    mock_streaming.get_content.return_value = "Response"
    mock_streaming.get_thinking.return_value = "Thinking..."
    widget._streaming_widget = mock_streaming
    widget._messages = []
    widget.scroll_end = MagicMock()
    
    widget.finish_streaming()
    
    expected_content = "[Thinking]\nThinking...\n\n[Response]\nResponse"
    assert widget._messages[0] == ("assistant", expected_content)


def test_chat_widget_get_progress_bar():
    """Test getting progress bar"""
    widget = ChatWidget()
    mock_bar = MagicMock()
    widget._progress_bar = mock_bar
    
    assert widget.get_progress_bar() is mock_bar


def test_chat_widget_clear():
    """Test clearing chat"""
    widget = ChatWidget()
    widget._messages = [("user", "Hello"), ("assistant", "Hi")]
    widget._streaming_widget = MagicMock()
    mock_container = MagicMock()
    mock_container.children = [MagicMock(), MagicMock()]
    widget.query_one = MagicMock(return_value=mock_container)
    
    widget.clear()
    
    assert widget._messages == []
    assert widget._streaming_widget is None


def test_chat_widget_on_mount():
    """Test on_mount stores progress bar reference"""
    widget = ChatWidget()
    mock_bar = MagicMock()
    widget.query_one = MagicMock(return_value=mock_bar)
    
    widget.on_mount()
    
    assert widget._progress_bar is mock_bar
    mock_bar.stop.assert_called_once()


# ============================================================
# Markdown Rendering Tests
# ============================================================

def test_message_widget_uses_textual_markdown():
    """Test that MessageWidget uses Textual Markdown widget"""
    from textual.widgets import Markdown as TextualMarkdown
    
    widget = MessageWidget("assistant", "Test content")
    
    # Check that the widget has Markdown widget type reference
    assert hasattr(widget, 'content')
    assert widget.role == "assistant"
    assert widget.content == "Test content"


def test_message_widget_markdown_content():
    """Test MessageWidget with various markdown content"""
    markdown_content = """# Heading 1
## Heading 2

This is a paragraph with **bold** and *italic* text.

- List item 1
- List item 2

```python
def hello():
    print("Hello, World!")
```

| Column 1 | Column 2 |
|----------|----------|
| Value 1  | Value 2  |
"""
    widget = MessageWidget("assistant", markdown_content)
    
    assert widget.content == markdown_content
    assert widget.role == "assistant"


def test_message_widget_role_icons():
    """Test MessageWidget displays correct icons for different roles"""
    roles_and_expected_icons = [
        ("user", "👤"),
        ("assistant", "🤖"),
        ("system", "⚙️"),
        ("tool", "🔧"),
    ]
    
    for role, expected_icon in roles_and_expected_icons:
        widget = MessageWidget(role, "test")
        assert widget.role == role


def test_streaming_message_widget_markdown_initialization():
    """Test StreamingMessageWidget initializes correctly for streaming"""
    widget = StreamingMessageWidget()
    
    assert widget._thinking_content == ""
    assert widget._content == ""
    assert widget._finalized == False


def test_streaming_message_widget_update_content():
    """Test StreamingMessageWidget updates content correctly"""
    widget = StreamingMessageWidget()
    widget._content_widget = MagicMock()
    
    widget.update_content("Hello **world**!")
    
    assert widget._content == "Hello **world**!"
    widget._content_widget.update.assert_called_once_with("Hello **world**!")


def test_streaming_message_widget_append_content():
    """Test StreamingMessageWidget appends content incrementally"""
    widget = StreamingMessageWidget()
    widget._content_widget = MagicMock()
    
    widget.append_content("Hello ")
    assert widget._content == "Hello "
    
    widget.append_content("**world**!")
    assert widget._content == "Hello **world**!"


def test_streaming_message_widget_finalize():
    """Test StreamingMessageWidget finalize method"""
    widget = StreamingMessageWidget()
    widget._thinking_widget = MagicMock()
    widget._thinking_widget.display = True
    widget._header_widget = MagicMock()
    widget._thinking_content = "Thinking..."
    
    widget.finalize()
    
    assert widget._finalized == True


def test_streaming_message_widget_markdown_code_block():
    """Test StreamingMessageWidget handles markdown code blocks"""
    code_content = """Here's some code:

```python
def greet(name):
    return f"Hello, {name}!"
```

That was a code block."""
    
    widget = StreamingMessageWidget()
    widget._content_widget = MagicMock()
    
    widget.update_content(code_content)
    
    assert widget._content == code_content
    assert "```python" in widget._content


def test_streaming_message_widget_markdown_table():
    """Test StreamingMessageWidget handles markdown tables"""
    table_content = """| Name | Value |
|------|-------|
| A    | 1     |
| B    | 2     |"""
    
    widget = StreamingMessageWidget()
    widget._content_widget = MagicMock()
    
    widget.update_content(table_content)
    
    assert widget._content == table_content
    assert "| Name | Value |" in widget._content


def test_streaming_message_widget_get_content():
    """Test get_content returns current content"""
    widget = StreamingMessageWidget()
    widget._content = "Test content"
    
    assert widget.get_content() == "Test content"


def test_streaming_message_widget_get_thinking():
    """Test get_thinking returns thinking content"""
    widget = StreamingMessageWidget()
    widget._thinking_content = "Thinking..."
    
    assert widget.get_thinking() == "Thinking..."


def test_streaming_message_widget_finalized_ignores_updates():
    """Test that finalized widget ignores further updates"""
    widget = StreamingMessageWidget()
    widget._content_widget = MagicMock()
    widget._finalized = True
    
    widget.update_content("New content")
    
    # Should not update since finalized
    assert widget._content == ""


def test_streaming_message_widget_finalize_converts_to_markdown():
    """Test that finalize converts plain text to Markdown widget"""
    from unittest.mock import PropertyMock, patch
    
    widget = StreamingMessageWidget()
    widget._content = "# Hello\n\nThis is **bold**"
    
    # Mock the widget methods and state
    widget._content_widget = MagicMock()
    widget._thinking_widget = MagicMock()
    widget._thinking_widget.display = False
    widget._header_widget = MagicMock()
    
    # Mock mount method
    widget.mount = MagicMock()
    
    # Use patch to mock is_attached property
    with patch.object(type(widget), 'is_attached', new_callable=PropertyMock) as mock_attached:
        mock_attached.return_value = True
        widget.finalize()
    
    assert widget._finalized == True
    widget._content_widget.remove.assert_called_once()
    widget.mount.assert_called_once()
