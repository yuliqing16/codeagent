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
    assert '#chat-messages' in widget.DEFAULT_CSS
    assert '#chat-progress' in widget.DEFAULT_CSS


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
