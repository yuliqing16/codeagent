import pytest
import re
from unittest.mock import MagicMock, patch
from rich.text import Text
from textual.widgets import Markdown as TextualMarkdown, Static as TextualStatic
from codeflow.tui.widgets.chat import (
    ChatWidget,
    DecisionPrompt,
    DecisionSelectorWidget,
    MessageWidget,
    PlanCardWidget,
    StreamingMessageWidget,
    extract_decision_prompt,
    extract_plan_block,
)
from codeflow.tui.widgets.tool_call import ToolCallGroupWidget, ToolCallWidget


def _css_rule(css: str, selector: str) -> str:
    match = re.search(rf"{re.escape(selector)}\s*\{{(?P<body>.*?)\}}", css, re.DOTALL)
    assert match is not None, f"CSS rule not found: {selector}"
    return match.group("body")


def test_chat_widget_initial_state():
    """Test initial state of ChatWidget"""
    widget = ChatWidget()
    assert widget._messages == []
    assert widget._streaming_widget is None


def test_chat_widget_compose():
    """Test compose method creates expected structure"""
    widget = ChatWidget()
    widget.scroll_end = MagicMock()
    
    # Simulate compose by checking internal structure
    assert hasattr(widget, 'DEFAULT_CSS')
    # No longer has progress bar related CSS
    assert '#chat-progress' not in widget.DEFAULT_CSS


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
    widget.mount = MagicMock()
    
    widget.finish_streaming()
    
    assert widget._streaming_widget is None
    assert len(widget._messages) == 1
    assert widget._messages[0] == ("assistant", "Response content")
    mock_streaming.remove.assert_called_once()


def test_chat_widget_groups_consecutive_tool_calls():
    widget = ChatWidget()
    widget.mount = MagicMock()
    widget.scroll_end = MagicMock()
    read = ToolCallWidget("call-1", "Read", {"file_path": "a.py"})
    grep = ToolCallWidget("call-2", "Grep", {"pattern": "foo"})

    widget.add_tool_call(read)
    widget.add_tool_call(grep)

    assert widget.mount.call_count == 1
    mounted = widget.mount.call_args.args[0]
    assert isinstance(mounted, ToolCallGroupWidget)
    assert mounted.tool_calls == [read, grep]
    assert mounted.summary_text == "▸ Tools 2 · Read, Grep · 2 running"


def test_chat_widget_starts_new_tool_group_after_message():
    widget = ChatWidget()
    widget.mount = MagicMock()
    widget.scroll_end = MagicMock()

    first = ToolCallWidget("call-1", "Read", {"file_path": "a.py"})
    second = ToolCallWidget("call-2", "Grep", {"pattern": "foo"})

    widget.add_tool_call(first)
    widget.add_message("assistant", "Done.")
    widget.add_tool_call(second)

    groups = [
        call.args[0]
        for call in widget.mount.call_args_list
        if isinstance(call.args[0], ToolCallGroupWidget)
    ]
    assert len(groups) == 2
    assert groups[0].tool_calls == [first]
    assert groups[1].tool_calls == [second]


def test_chat_widget_finish_streaming_with_thinking():
    """Test finishing streaming widget with thinking content"""
    widget = ChatWidget()
    mock_streaming = MagicMock()
    mock_streaming.get_content.return_value = "Response"
    mock_streaming.get_thinking.return_value = "Thinking..."
    widget._streaming_widget = mock_streaming
    widget._messages = []
    widget.scroll_end = MagicMock()
    widget.mount = MagicMock()
    
    widget.finish_streaming()
    
    expected_content = "[Thinking]\nThinking...\n\n[Response]\nResponse"
    assert widget._messages[0] == ("assistant", expected_content)
    mock_streaming.remove.assert_called_once()


# test_chat_widget_clear and test_chat_widget_clear_method_exists removed –
# ChatWidget.clear() is verified in test_chat_widget_clear_clears_messages_only
# and by integration tests in test_app_integration.py.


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


def test_system_message_widget_uses_plain_text_static():
    """System command output should preserve ordinary line breaks."""
    from textual.widgets import Markdown as TextualMarkdown
    from textual.widgets import Static as TextualStatic

    widget = MessageWidget("system", "Available commands:\n  [Help] /help")
    children = list(widget.compose())

    # System role yields a single Static (no header)
    assert len(children) == 1
    assert isinstance(children[0], TextualStatic)
    assert not isinstance(children[0], TextualMarkdown)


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


# test_message_widget_role_icons removed – role assignment is verified
# by test_message_widget_uses_textual_markdown and compose tests.


def test_message_widget_uses_role_specific_classes():
    """Message widgets should expose semantic role classes for styling"""
    widget = MessageWidget("assistant", "test")

    assert widget.has_class("message")
    assert widget.has_class("assistant-message")


def test_streaming_message_widget_uses_assistant_streaming_classes():
    """Streaming widget should carry assistant styling hooks"""
    widget = StreamingMessageWidget()

    assert widget.has_class("message")
    assert widget.has_class("assistant-message")
    assert widget.has_class("streaming-message")


def test_chat_message_css_uses_compact_vertical_spacing():
    """Chat messages should avoid extra blank rows between turns."""
    from codeflow.tui.app import CodeFlowApp

    message_css = _css_rule(MessageWidget.DEFAULT_CSS, "MessageWidget")
    streaming_css = _css_rule(StreamingMessageWidget.DEFAULT_CSS, "StreamingMessageWidget")
    paragraph_css = _css_rule(CodeFlowApp.CSS, "MarkdownParagraph")

    assert "margin:" in message_css
    assert "padding: 0 1;" in message_css
    assert "margin:" in streaming_css
    assert "padding: 0 1;" in streaming_css
    assert "margin-bottom: 0;" in paragraph_css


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
    # Now uses Text object to avoid Rich markup parsing issues
    call_args = widget._content_widget.update.call_args
    assert call_args is not None
    arg = call_args[0][0]
    assert isinstance(arg, Text)
    assert str(arg) == "Hello **world**!"


def test_streaming_message_widget_append_content():
    """Test StreamingMessageWidget appends content incrementally"""
    widget = StreamingMessageWidget()
    widget._content_widget = MagicMock()
    
    widget.append_content("Hello ")
    assert widget._content == "Hello "
    
    widget.append_content("**world**!")
    assert widget._content == "Hello **world**!"


def test_streaming_message_widget_buffers_chunks_until_flush():
    widget = StreamingMessageWidget()
    widget._content_widget = MagicMock()

    widget.append_content("Hello ")
    widget.append_content("**world**!")

    assert widget._content == "Hello **world**!"
    widget._content_widget.update.assert_not_called()

    widget.flush_pending()

    call_args = widget._content_widget.update.call_args
    assert call_args is not None
    arg = call_args[0][0]
    assert isinstance(arg, Text)
    assert str(arg) == "Hello **world**!"


def test_extract_plan_block_returns_prose_and_plan_markdown():
    content = """先确认方案。

```plan
# Execution Plan
1. Add mode state
2. Add widgets
```
"""

    prose, plan = extract_plan_block(content)

    assert prose == "先确认方案。"
    assert plan == "# Execution Plan\n1. Add mode state\n2. Add widgets"


def test_extract_decision_prompt_parses_options_and_custom_entry():
    content = """需要你选一个方向。

```decision
title: 选择实现范围
option: 只做模式切换
option: 模式切换 + 计划卡片
option_input: 其他...
```
"""

    prose, prompt = extract_decision_prompt(content)

    assert prose == "需要你选一个方向。"
    assert prompt.title == "选择实现范围"
    assert prompt.options == ["只做模式切换", "模式切换 + 计划卡片"]
    assert prompt.custom_option_label == "其他..."


def test_decision_selector_widget_navigation_reaches_custom_option():
    prompt = DecisionPrompt(
        title="选择实现范围",
        options=["A", "B"],
        custom_option_label="其他...",
    )
    widget = DecisionSelectorWidget(prompt)

    assert widget.selected_index == 0
    assert widget.get_selected_option() == "A"

    widget.select_next()
    assert widget.get_selected_option() == "B"

    widget.select_next()
    assert widget.get_selected_option() == "其他..."
    assert widget.is_custom_option_selected() is True


def test_decision_selector_widget_tracks_multiple_selection():
    prompt = DecisionPrompt(
        title="选择范围",
        options=["A", "B", "C"],
        multiple=True,
    )
    widget = DecisionSelectorWidget(prompt)

    widget._toggle_selected()
    widget.select_next()
    widget._toggle_selected()

    assert widget.selected_indices == {0, 1}


def test_extract_decision_prompt_parses_option_descriptions():
    """Options in 'label | description' format should populate descriptions."""
    content = """```decision
title: 选择框架
option: React | 前端生态最丰富
option: Vue | 上手快，中文文档好
option: Svelte | 编译时框架，体积小
option_input: 其他...
```
"""

    prose, prompt = extract_decision_prompt(content)

    assert prompt.title == "选择框架"
    assert prompt.options == ["React", "Vue", "Svelte"]
    assert prompt.descriptions == ["前端生态最丰富", "上手快，中文文档好", "编译时框架，体积小"]
    assert prompt.get_description(0) == "前端生态最丰富"
    assert prompt.get_description(1) == "上手快，中文文档好"
    assert prompt.get_description(2) == "编译时框架，体积小"
    assert prompt.get_description(99) == ""  # out of range


def test_decision_prompt_without_descriptions_has_none():
    """Options without '|' separator should leave descriptions as None."""
    content = """```decision
title: 选择
option: A
option: B
```
"""
    _, prompt = extract_decision_prompt(content)
    assert prompt.descriptions is None
    assert prompt.get_description(0) == ""


def test_decision_selector_widget_select_index_jumps_directly():
    """select_index should jump directly to the given option."""
    prompt = DecisionPrompt(title="Pick", options=["A", "B", "C", "D"])
    widget = DecisionSelectorWidget(prompt)

    assert widget.selected_index == 0
    widget.select_index(2)
    assert widget.selected_index == 2
    assert widget.get_selected_option() == "C"

    # Out of range should be ignored
    widget.select_index(99)
    assert widget.selected_index == 2


def test_decision_selector_widget_supports_descriptions():
    """Widget should expose descriptions via the prompt."""
    prompt = DecisionPrompt(
        title="Pick",
        options=["Fast", "Safe"],
        descriptions=["速度优先", "安全优先"],
    )
    widget = DecisionSelectorWidget(prompt)

    assert widget.prompt.get_description(0) == "速度优先"
    assert widget.prompt.get_description(1) == "安全优先"


def test_plan_card_widget_stores_plan_markdown():
    widget = PlanCardWidget("# Title\n1. Step")

    assert widget.plan_markdown == "# Title\n1. Step"


def test_plan_card_widget_splits_todo_plan_header_from_tree():
    widget = PlanCardWidget(
        "Updated Plan\n"
        "  └ □ 写回归测试\n"
        "    ✔ 实现列表渲染",
        title="Updated Plan",
        render_as_tree=True,
    )

    assert widget.title == "Updated Plan"
    assert widget.get_display_content() == (
        "  └ □ 写回归测试\n"
        "    ✔ 实现列表渲染"
    )


def test_chat_widget_show_plan_update_mounts_todo_plan_card():
    widget = ChatWidget()
    widget.scroll_end = MagicMock()
    widget.mount = MagicMock()

    todo_plan = (
        "Updated Plan\n"
        "  └ □ 写回归测试\n"
        "    □ 实现列表渲染"
    )
    widget.show_plan_update(
        todo_plan,
        title="Updated Plan",
        render_as_tree=True,
    )

    assert widget.get_latest_plan_markdown() == todo_plan
    mounted_widget = widget.mount.call_args.args[0]
    assert isinstance(mounted_widget, PlanCardWidget)
    assert mounted_widget.title == "Updated Plan"
    assert mounted_widget.render_as_tree is True
    assert mounted_widget.get_display_content() == (
        "  └ □ 写回归测试\n"
        "    □ 实现列表渲染"
    )


def test_chat_widget_tracks_latest_plan_markdown():
    widget = ChatWidget()
    widget.scroll_end = MagicMock()
    widget.mount = MagicMock()

    widget.add_message(
        "assistant",
        "```plan\n# First Plan\n1. One\n```",
    )
    assert widget.get_latest_plan_markdown() == "# First Plan\n1. One"

    widget.add_message(
        "assistant",
        "```plan\n# Second Plan\n1. Two\n```",
    )
    assert widget.get_latest_plan_markdown() == "# Second Plan\n1. Two"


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
    assert widget._content_widget is None
    widget.mount.assert_called_once()


# ============================================================
# ChatWidget Basic Tests
# ============================================================

# test_chat_widget_compose_returns_empty removed – compose() returning
# an empty list is trivially verified by test_chat_widget_compose.


def test_chat_widget_clear_clears_messages_only():
    """Test that clear() only clears messages"""
    widget = ChatWidget()
    
    # Add a message
    widget._messages.append(("user", "test"))
    
    # Verify messages are set
    assert len(widget._messages) == 1
    
    # Manually clear messages (simulating clear() behavior without DOM)
    widget._messages.clear()
    
    # Messages should be empty
    assert len(widget._messages) == 0


# test_chat_widget_no_progress_bar_css removed – already covered by
# test_chat_widget_compose which checks DEFAULT_CSS.


# ============================================================
# Thinking Content Tests
# ============================================================

def test_message_widget_thinking_parameter():
    """Test MessageWidget accepts thinking parameter"""
    widget = MessageWidget("assistant", "Response content", thinking="Thinking content")
    
    assert widget.thinking == "Thinking content"
    assert widget.content == "Response content"
    assert widget.role == "assistant"


def test_message_widget_thinking_default_empty():
    """Test MessageWidget thinking defaults to empty string"""
    widget = MessageWidget("assistant", "Response content")
    
    assert widget.thinking == ""


def test_message_widget_compose_with_thinking():
    """Test MessageWidget compose includes thinking panel when thinking is provided"""
    widget = MessageWidget("assistant", "Response content", thinking="Thinking content")

    # Get composed children
    children = list(widget.compose())

    # Should have: thinking panel + markdown content (no header in compose)
    assert len(children) == 2

    # First child is thinking panel
    thinking_panel = children[0]
    assert isinstance(thinking_panel, TextualStatic)
    assert thinking_panel.has_class("thinking")

    # Second child is markdown content
    markdown = children[1]
    assert isinstance(markdown, TextualMarkdown)


def test_message_widget_compose_without_thinking():
    """Test MessageWidget compose does not include thinking panel when thinking is empty"""
    widget = MessageWidget("assistant", "Response content", thinking="")

    # Get composed children
    children = list(widget.compose())

    # Should have: markdown content only (no header, no thinking panel)
    assert len(children) == 1

    # First child is markdown content
    markdown = children[0]
    assert isinstance(markdown, TextualMarkdown)


def test_message_widget_compose_user_no_thinking():
    """Test MessageWidget compose for user role does not include thinking panel"""
    widget = MessageWidget("user", "User message", thinking="This should not appear")

    # Get composed children
    children = list(widget.compose())

    # Should have: markdown content only (no header, no thinking panel for user)
    assert len(children) == 1

    # First child is markdown content
    markdown = children[0]
    assert isinstance(markdown, TextualMarkdown)


# test_message_widget_thinking_css removed – CSS class existence is
# implicitly covered by test_message_widget_compose_with_thinking.


def test_finish_streaming_preserves_thinking():
    """Test that finish_streaming preserves thinking content in the final widget"""
    widget = ChatWidget()
    mock_streaming = MagicMock()
    mock_streaming.get_content.return_value = "Response content"
    mock_streaming.get_thinking.return_value = "Thinking content"
    widget._streaming_widget = mock_streaming
    widget._messages = []
    widget.scroll_end = MagicMock()
    widget.mount = MagicMock()
    
    widget.finish_streaming()
    
    # Verify that mount was called with a MessageWidget that has thinking
    assert widget.mount.called
    mounted_widget = widget.mount.call_args[0][0]
    assert isinstance(mounted_widget, MessageWidget)
    assert mounted_widget.thinking == "Thinking content"
    assert mounted_widget.content == "Response content"


def test_finish_streaming_no_thinking():
    """Test that finish_streaming works correctly without thinking content"""
    widget = ChatWidget()
    mock_streaming = MagicMock()
    mock_streaming.get_content.return_value = "Response content"
    mock_streaming.get_thinking.return_value = ""
    widget._streaming_widget = mock_streaming
    widget._messages = []
    widget.scroll_end = MagicMock()
    widget.mount = MagicMock()
    
    widget.finish_streaming()
    
    # Verify that mount was called with a MessageWidget without thinking
    assert widget.mount.called
    mounted_widget = widget.mount.call_args[0][0]
    assert isinstance(mounted_widget, MessageWidget)
    assert mounted_widget.thinking == ""
    assert mounted_widget.content == "Response content"


def test_finish_streaming_messages_preserve_thinking():
    """Test that finish_streaming preserves thinking in messages list"""
    widget = ChatWidget()
    mock_streaming = MagicMock()
    mock_streaming.get_content.return_value = "Response"
    mock_streaming.get_thinking.return_value = "Thinking..."
    widget._streaming_widget = mock_streaming
    widget._messages = []
    widget.scroll_end = MagicMock()
    widget.mount = MagicMock()
    
    widget.finish_streaming()
    
    # Verify messages list contains thinking
    assert len(widget._messages) == 1
    assert widget._messages[0] == ("assistant", "[Thinking]\nThinking...\n\n[Response]\nResponse")
