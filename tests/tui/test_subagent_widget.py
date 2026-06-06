import pytest
from codeflow.tui.widgets.subagent import SubAgentWidget


def test_subagent_widget_initial_state():
    """Test SubAgentWidget initializes with default values."""
    widget = SubAgentWidget(
        task_id="test-1",
        description="test task",
        subagent_type="explore",
    )
    assert widget._task_id == "test-1"
    assert widget._description == "test task"
    assert widget._subagent_type == "explore"
    assert widget._status == "pending"
    assert widget._turn == 0
    assert widget._max_turns == 3
    assert widget._tool_calls_count == 0
    assert widget._tool_log == []
    assert widget._streaming_text == ""
    assert widget._streaming_active is False
    assert widget._expanded is False


def test_subagent_widget_max_turns_from_constructor():
    """SubAgentWidget accepts max_turns from constructor."""
    widget = SubAgentWidget(
        task_id="t1",
        max_turns=5,
    )
    assert widget._max_turns == 5

    widget2 = SubAgentWidget(task_id="t2", max_turns=10)
    assert widget2._max_turns == 10


def test_subagent_widget_update_status_turn_resets_streaming():
    """update_status with a new turn resets streaming state."""
    widget = SubAgentWidget(task_id="t1")
    widget._streaming_active = True
    widget._streaming_turn = 0
    widget._streaming_text = "old content"

    widget.update_status("running", turn=1)

    assert widget._turn == 1
    assert widget._streaming_turn == 1
    assert widget._streaming_active is False
    assert widget._streaming_text == "old content"


def test_subagent_widget_update_status_same_turn_preserves_streaming():
    """update_status with the same turn preserves streaming state."""
    widget = SubAgentWidget(task_id="t1")
    widget._streaming_active = True
    widget._streaming_turn = 1
    widget._streaming_text = "keep me"

    widget.update_status("running", turn=1)

    assert widget._turn == 1
    assert widget._streaming_turn == 1
    assert widget._streaming_active is True
    assert widget._streaming_text == "keep me"


def test_subagent_widget_add_content_starts_new_stream():
    """add_content starts a new stream when not active."""
    widget = SubAgentWidget(task_id="t1")

    widget.add_content("Hello")

    assert widget._streaming_active is True
    assert widget._streaming_text == "Hello"


def test_subagent_widget_add_content_appends_on_active_stream():
    """add_content appends when streaming is active."""
    widget = SubAgentWidget(task_id="t1")

    widget.add_content("Hello")
    widget.add_content(" world")
    widget.add_content("!")

    assert widget._streaming_active is True
    assert widget._streaming_text == "Hello world!"


def test_subagent_widget_add_tool_event_resets_streaming():
    """add_tool_event resets streaming_active so next add_content starts fresh."""
    widget = SubAgentWidget(task_id="t1")
    widget.add_content("streaming before tool")
    assert widget._streaming_active is True

    widget.add_tool_event("Read", "call-1", target="file.py")

    assert widget._streaming_active is False
    assert widget._streaming_text == "streaming before tool"

    widget.add_content("streaming after tool")

    assert widget._streaming_active is True
    assert widget._streaming_text == "streaming after tool"


def test_subagent_widget_tool_end_updates_existing_targeted_event():
    """tool_end should update the start row so the target stays visible."""
    widget = SubAgentWidget(task_id="t1")

    widget.add_tool_event("Read", "call-1", target="codeflow/tui/app.py", status="running")
    widget.add_tool_event("Read", "call-1", is_error=False, status="success")

    assert widget._tool_log == ["  ✓ Read codeflow/tui/app.py"]


def test_subagent_widget_add_content_after_tool_creates_new_entry():
    """After a tool event, add_content creates a fresh stream entry."""
    widget = SubAgentWidget(task_id="t1")

    widget.add_content("first stream")
    widget.add_tool_event("Read", "call-1", target="file.py")
    widget.add_content("second stream")

    assert widget._streaming_text == "second stream"
    assert len(widget._tool_log) == 1
    assert "Read" in widget._tool_log[0]


def test_subagent_widget_completed_status_disables_streaming():
    """Completed status disables streaming_active."""
    widget = SubAgentWidget(task_id="t1")
    widget.add_content("some content")
    assert widget._streaming_active is True

    widget.update_status("completed", result_preview="done")

    assert widget._status == "completed"
    assert widget._streaming_active is False


def test_subagent_widget_max_turns_default():
    """Default max_turns is 3 matching AgentRoleConfig default."""
    widget = SubAgentWidget(task_id="t1")
    assert widget._max_turns == 3


def test_subagent_widget_expand_toggle():
    """expand toggles _expanded and CSS class."""
    widget = SubAgentWidget(task_id="t1")
    assert widget._expanded is False

    widget.expand()
    assert widget._expanded is True

    widget.expand()
    assert widget._expanded is False
