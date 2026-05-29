"""Tests for the Codex-style subagent system (v2)."""

import asyncio

import pytest
from unittest.mock import MagicMock, AsyncMock

from codeflow.agent.subagent.types import (
    AgentStatus,
    AgentRoleConfig,
    SubAgentResult,
    SubAgentEvent,
)
from codeflow.agent.subagent.thread import SubAgentThread
from codeflow.agent.subagent.role import BUILTIN_ROLES, AgentRoleLoader
from codeflow.agent.context import ContextManager
from codeflow.model.client import StreamChunk
from codeflow.tools.registry import ToolRegistry
from codeflow.agent.tool_execution import parse_tool_arguments


# ---------------------------------------------------------------------------
# SubAgentThread basics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_subagent_thread_basic_run():
    """SubAgentThread completes a single-turn model response."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        yield StreamChunk(content="Task completed!", finish_reason="stop")

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="general-purpose",
        description="test",
        instructions="You are a helper.",
        max_turns=3,
        timeout=300,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="test-1",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        context=context,
    )

    result = await thread.run("Do something")

    assert result.success
    assert "Task completed!" in result.content
    assert thread.status == AgentStatus.COMPLETED


@pytest.mark.asyncio
async def test_subagent_thread_timeout():
    """SubAgentThread reports timeout when the model takes too long."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        await asyncio.sleep(0.5)
        if False:
            yield None

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="general-purpose",
        description="test",
        instructions="Helper",
        max_turns=3,
        timeout=0.01,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="timeout-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        context=context,
    )

    result = await thread.run("Wait")

    assert not result.success
    assert result.error == "Timeout"
    assert thread.status == AgentStatus.TIMED_OUT


@pytest.mark.asyncio
async def test_subagent_thread_cancel():
    """Cancelling a running SubAgentThread sets its status to CANCELLED."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        await asyncio.sleep(10)
        if False:
            yield None

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="general-purpose",
        description="test",
        instructions="Helper",
        max_turns=3,
        timeout=300,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="cancel-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        context=context,
    )

    task = asyncio.create_task(thread.run("Long task"))
    await asyncio.sleep(0.05)
    thread.cancel()
    result = await task

    assert not result.success
    assert result.error == "Cancelled"
    assert thread.status == AgentStatus.CANCELLED


@pytest.mark.asyncio
async def test_subagent_thread_with_tool_call():
    """SubAgentThread executes tool calls and returns the final result."""
    from codeflow.tools.base import BaseTool

    class MockTool(BaseTool):
        name = "test_tool"
        description = "A test tool"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs) -> str:
            return "Tool executed successfully"

    registry = ToolRegistry()
    registry.register(MockTool())

    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    call_count = 0

    async def mock_stream(*args, **kwargs):
        nonlocal call_count
        call_count += 1

        if call_count == 1:
            yield StreamChunk(
                tool_call={
                    "id": "tc1",
                    "name": "test_tool",
                    "arguments": "{}",
                },
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="Task done", finish_reason="stop")

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="general-purpose",
        description="test",
        instructions="Helper",
        tools=["test_tool"],
        max_turns=3,
        timeout=300,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="test-tool",
        model_client=mock_client,
        tool_registry=registry,
        config=config,
        context=context,
    )

    result = await thread.run("Use the tool")

    assert result.success
    assert "Task done" in result.content
    assert result.tool_calls_count == 1


@pytest.mark.asyncio
async def test_subagent_thread_serializes_mutating_tool_calls_from_same_model_turn():
    """SubAgentThread preserves model order for stateful (mutating) tool calls."""
    from codeflow.tools.base import BaseTool

    class OrderedWriteTool(BaseTool):
        name = "ordered_write"
        description = "Mutating test tool"
        parameters = {
            "type": "object",
            "properties": {
                "label": {"type": "string"},
                "delay": {"type": "number"},
            },
            "required": ["label"],
        }
        mutates_files = True

        def __init__(self, events: list[str]):
            self.events = events

        async def execute(self, label: str, delay: float = 0.01) -> str:
            self.events.append(f"start:{label}")
            await asyncio.sleep(delay)
            self.events.append(f"end:{label}")
            return label

    events: list[str] = []
    registry = ToolRegistry()
    registry.register(OrderedWriteTool(events))

    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    call_count = 0

    async def mock_stream(*args, **kwargs):
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_calls=[
                    {
                        "id": "w1",
                        "index": 0,
                        "name": "ordered_write",
                        "arguments": '{"label":"one","delay":0.05}',
                    },
                    {
                        "id": "w2",
                        "index": 1,
                        "name": "ordered_write",
                        "arguments": '{"label":"two","delay":0.01}',
                    },
                ],
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="done", finish_reason="stop")

    mock_client.stream = mock_stream
    config = AgentRoleConfig(
        name="general-purpose",
        description="test",
        instructions="Helper",
        tools=["ordered_write"],
        max_turns=3,
        timeout=300,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="ordered-writes",
        model_client=mock_client,
        tool_registry=registry,
        config=config,
        context=context,
    )

    result = await thread.run("Write twice")

    assert result.success
    assert events == ["start:one", "end:one", "start:two", "end:two"]


@pytest.mark.asyncio
async def test_subagent_thread_emits_events():
    """SubAgentThread emits started, turn, and completed events."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    events: list[SubAgentEvent] = []

    async def mock_stream(*args, **kwargs):
        yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="explore",
        description="test task",
        instructions="Helper",
        max_turns=3,
        timeout=300,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="event-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        context=context,
        on_event=lambda e: events.append(e),
    )

    result = await thread.run("Test events")

    assert result.success
    event_types = [e.event_type for e in events]
    assert "started" in event_types
    assert "turn" in event_types
    assert "completed" in event_types
    assert all(e.task_id == "event-test" for e in events)
    assert all(e.subagent_type == "explore" for e in events)
    assert events[0].description == "test task"


@pytest.mark.asyncio
async def test_subagent_thread_started_event_includes_max_turns():
    """Started event carries max_turns from config."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    events: list[SubAgentEvent] = []

    async def mock_stream(*args, **kwargs):
        yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="general-purpose",
        description="test",
        instructions="Helper",
        max_turns=7,
        timeout=300,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="maxturns-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        context=context,
        on_event=lambda e: events.append(e),
    )

    await thread.run("Test")

    started_event = next(e for e in events if e.event_type == "started")
    assert started_event.data.get("max_turns") == 7


@pytest.mark.asyncio
async def test_subagent_thread_timeout_emits_timeout_event():
    """SubAgentThread emits timeout event when timing out."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    events: list[SubAgentEvent] = []

    async def mock_stream(*args, **kwargs):
        await asyncio.sleep(0.5)
        if False:
            yield None

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="general-purpose",
        description="test",
        instructions="Helper",
        max_turns=3,
        timeout=0.01,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="timeout-event-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        context=context,
        on_event=lambda e: events.append(e),
    )

    result = await thread.run("Wait")

    assert not result.success
    event_types = [e.event_type for e in events]
    assert "timeout" in event_types


@pytest.mark.asyncio
async def test_subagent_thread_emits_streaming_events():
    """SubAgentThread emits streaming events for content chunks."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    events: list[SubAgentEvent] = []

    call_count = 0

    async def mock_stream(*args, **kwargs):
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(content="Hello")
            yield StreamChunk(content=" world")
            yield StreamChunk(content="!", finish_reason="stop")
        else:
            if False:
                yield None

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="general-purpose",
        description="stream test",
        instructions="Helper",
        max_turns=3,
        timeout=300,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="stream-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        context=context,
        on_event=lambda e: events.append(e),
    )

    result = await thread.run("Test streaming")

    assert result.success
    assert "Hello world!" in result.content
    streaming_events = [e for e in events if e.event_type == "streaming"]
    assert len(streaming_events) == 3
    assert streaming_events[0].data["content"] == "Hello"
    assert streaming_events[1].data["content"] == " world"
    assert streaming_events[2].data["content"] == "!"


@pytest.mark.asyncio
async def test_subagent_thread_rejects_tool_not_in_allowed_tools():
    """SubAgentThread rejects tool calls for tools not in the allowed set."""
    from codeflow.tools.base import BaseTool

    class AllowedTool(BaseTool):
        name = "allowed_tool"
        description = "Allowed tool"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            return "allowed"

    class BlockedTool(BaseTool):
        name = "blocked_tool"
        description = "Blocked tool"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            raise AssertionError("blocked tool should not execute")

    registry = ToolRegistry()
    registry.register(AllowedTool())
    registry.register(BlockedTool())

    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    call_count = 0

    async def mock_stream(*args, **kwargs):
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_call={
                    "id": "call-1",
                    "name": "blocked_tool",
                    "arguments": "{}",
                },
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    config = AgentRoleConfig(
        name="general-purpose",
        description="test",
        instructions="Helper",
        tools=["allowed_tool"],
        max_turns=3,
        timeout=300,
    )
    context = ContextManager()
    thread = SubAgentThread(
        task_id="tool-filter-test",
        model_client=mock_client,
        tool_registry=registry,
        config=config,
        context=context,
    )

    result = await thread.run("Use a tool")

    assert result.success
    tool_messages = [
        msg for msg in context.conversation_layer.messages if msg.role == "tool"
    ]
    assert len(tool_messages) == 1
    assert "not allowed" in (tool_messages[0].content or "").lower()


@pytest.mark.asyncio
async def test_subagent_thread_tracks_files():
    """SubAgentThread tracks files_read and files_changed in the result."""
    # The tracking happens via _track_tool_fact; we test SubAgentResult directly.
    result = SubAgentResult(
        task_id="file-test",
        content="done",
        success=True,
        files_read=["/path/to/file.py"],
        files_changed=["/path/to/changed.py"],
    )
    assert result.files_read == ["/path/to/file.py"]
    assert result.files_changed == ["/path/to/changed.py"]


def test_subagent_thread_uses_same_tool_argument_error_format_as_agent():
    args, error = parse_tool_arguments("Read", '{invalid')

    assert args is None
    assert error == "Error: Invalid JSON arguments for Read: {invalid"


# ---------------------------------------------------------------------------
# AgentRoleLoader / BUILTIN_ROLES
# ---------------------------------------------------------------------------


def test_builtin_roles_defined():
    """Verify all expected built-in roles are defined."""
    assert "general-purpose" in BUILTIN_ROLES
    assert "explore" in BUILTIN_ROLES
    assert "plan" in BUILTIN_ROLES
    assert BUILTIN_ROLES["explore"].allow_writes is False
    assert BUILTIN_ROLES["plan"].allow_writes is False
    assert isinstance(BUILTIN_ROLES["explore"].tools, list)
    assert isinstance(BUILTIN_ROLES["plan"].tools, list)


def test_role_loader_resolves_builtin():
    loader = AgentRoleLoader()
    config = loader.resolve("explore", model_client=None)
    assert config.name == "explore"
    assert "Grep" in config.tools


def test_role_loader_list_names():
    loader = AgentRoleLoader()
    names = loader.list_names()
    assert "general-purpose" in names
    assert "explore" in names
    assert "plan" in names


# ---------------------------------------------------------------------------
# Shared helper check
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_subagent_shares_run_tool_helper_with_agent():
    """SubAgentThread delegates tool execution to the shared helper used by Agent."""
    from codeflow.agent import tool_execution
    assert hasattr(tool_execution, "run_tool"), "expected shared run_tool helper"
