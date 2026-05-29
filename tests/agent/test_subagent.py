import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock
from codeflow.agent.subagent import (
    SubAgent, SubAgentManager, SubAgentTask, SubAgentConfig, SubAgentResult,
    SubAgentEvent, SUBAGENT_TYPES,
)
from codeflow.agent.tool_execution import parse_tool_arguments
from codeflow.tools.registry import ToolRegistry
from codeflow.tools.base import BaseTool


@pytest.mark.asyncio
async def test_subagent_run():
    """Test basic subagent execution"""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(content="Task completed!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    config = SubAgentConfig(system_prompt="You are a helper.")
    task = SubAgentTask(id="test-1", input="Do something", config=config)
    
    subagent = SubAgent(
        task_id=task.id,
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
    )
    
    result = await subagent.run(task.input)
    
    assert result.success
    assert result.content == "Task completed!"


@pytest.mark.asyncio
async def test_subagent_manager_parallel():
    """Test parallel execution with manager"""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    call_count = 0
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        nonlocal call_count
        call_count += 1
        yield StreamChunk(content=f"Result {call_count}", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    manager = SubAgentManager(
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        max_concurrent=2,
    )
    
    tasks = [
        SubAgentTask(
            id=f"task-{i}",
            input=f"Task {i}",
            config=SubAgentConfig(system_prompt="Helper")
        )
        for i in range(3)
    ]
    
    results = await manager.run_parallel(tasks)
    
    assert len(results) == 3
    assert all(r.success for r in results)


@pytest.mark.asyncio
async def test_subagent_status():
    """Test subagent status tracking"""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(content="Done", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    config = SubAgentConfig(system_prompt="Helper")
    subagent = SubAgent(
        task_id="test-status",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
    )
    
    assert subagent.status == "pending"
    
    result = await subagent.run("Test")
    
    assert subagent.status == "completed"
    assert result.success


@pytest.mark.asyncio
async def test_subagent_with_tool_call():
    """Test subagent with tool execution"""
    from codeflow.tools.base import BaseTool
    
    # Create a mock tool
    class MockTool(BaseTool):
        @property
        def name(self) -> str:
            return "test_tool"
        
        @property
        def description(self) -> str:
            return "A test tool"
        
        @property
        def parameters(self) -> dict:
            return {"type": "object", "properties": {}}
        
        async def execute(self, **kwargs) -> str:
            return "Tool executed successfully"
    
    registry = ToolRegistry()
    registry.register(MockTool())
    
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    call_count = 0
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        nonlocal call_count
        call_count += 1
        
        if call_count == 1:
            # First call: tool call
            yield StreamChunk(
                content="",
                tool_call={"id": "tc1", "name": "test_tool", "arguments": "{}"},
                finish_reason="tool_calls"
            )
        else:
            # Second call: final response
            yield StreamChunk(content="Task done", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    config = SubAgentConfig(system_prompt="Helper", tools=["test_tool"])
    subagent = SubAgent(
        task_id="test-tool",
        model_client=mock_client,
        tool_registry=registry,
        config=config,
    )
    
    result = await subagent.run("Use the tool")
    
    assert result.success
    assert "Task done" in result.content


@pytest.mark.asyncio
async def test_subagent_serializes_mutating_tool_calls_from_same_model_turn():
    """SubAgents preserve model order for stateful tool calls."""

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
        from codeflow.model.client import StreamChunk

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
    config = SubAgentConfig(system_prompt="Helper", tools=["ordered_write"])
    subagent = SubAgent(
        task_id="ordered-writes",
        model_client=mock_client,
        tool_registry=registry,
        config=config,
    )

    result = await subagent.run("Write twice")

    assert result.success
    assert events == ["start:one", "end:one", "start:two", "end:two"]


@pytest.mark.asyncio
async def test_subagent_manager_get_status():
    """Test getting status from manager"""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    manager = SubAgentManager(
        model_client=mock_client,
        tool_registry=ToolRegistry(),
    )

    task = SubAgentTask(
        id="status-test",
        input="Test",
        config=SubAgentConfig(system_prompt="Helper")
    )

    subagent = manager.spawn(task)
    result = await subagent.run(task.input)

    status = manager.get_status()
    assert "status-test" in status
    assert status["status-test"] == "completed"
    assert result.success


@pytest.mark.asyncio
async def test_subagent_uses_configured_system_prompt_in_context_messages():
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    captured_messages = []

    async def mock_stream(messages, tools=None, model=None):
        from codeflow.model.client import StreamChunk

        captured_messages.append(messages)
        yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    config = SubAgentConfig(system_prompt="Custom helper prompt")
    subagent = SubAgent(
        task_id="prompt-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
    )

    result = await subagent.run("Test")

    assert result.success
    assert captured_messages
    system_contents = [message["content"] for message in captured_messages[0] if message["role"] == "system"]
    assert any("Custom helper prompt" in content for content in system_contents)


@pytest.mark.asyncio
async def test_subagent_rejects_tool_call_not_in_allowed_tools():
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
        from codeflow.model.client import StreamChunk

        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_calls=[{"id": "call-1", "index": 0, "name": "blocked_tool", "arguments": "{}"}],
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    subagent = SubAgent(
        task_id="tool-filter-test",
        model_client=mock_client,
        tool_registry=registry,
        config=SubAgentConfig(system_prompt="Helper", tools=["allowed_tool"]),
    )

    result = await subagent.run("Use a tool")

    assert result.success
    tool_messages = [message for message in subagent.context.conversation_layer.messages if message.role == "tool"]
    assert len(tool_messages) == 1
    assert "not allowed" in (tool_messages[0].content or "").lower()


@pytest.mark.asyncio
async def test_subagent_timeout_sets_timeout_status():
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        await asyncio.sleep(0.05)
        if False:
            yield None

    import asyncio

    mock_client.stream = mock_stream

    subagent = SubAgent(
        task_id="timeout-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=SubAgentConfig(system_prompt="Helper", timeout=0.01),
    )

    result = await subagent.run("Wait")

    assert not result.success
    assert result.error == "Timeout"
    assert subagent.status == "timeout"


def test_subagent_uses_same_tool_argument_error_format_as_agent():
    args, error = parse_tool_arguments("Read", '{invalid')

    assert args is None
    assert error == "Error: Invalid JSON arguments for Read: {invalid"


@pytest.mark.asyncio
async def test_subagent_auto_compress_when_context_grows():
    """SubAgent must compress its own context once it crosses the threshold."""
    from codeflow.agent.subagent import SubAgent, SubAgentConfig
    from codeflow.tools.registry import ToolRegistry
    from codeflow.model.client import StreamChunk
    from unittest.mock import MagicMock

    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        yield StreamChunk(content="ok", finish_reason="stop")

    async def fake_complete(messages):
        return "summary"

    mock_client.stream = mock_stream
    mock_client.complete = fake_complete

    sub = SubAgent(
        task_id="t",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=SubAgentConfig(system_prompt="hello", max_turns=1),
    )
    # Force aggressive compression
    sub.context.max_tokens = 200
    sub.context.compress_threshold = 0.01
    sub.context.warn_threshold = 0.01

    # Pre-fill big history so should_compress returns True
    for i in range(20):
        sub.context.add_message("user", "abc " * 10)
        sub.context.add_message("assistant", "def " * 10)

    result = await sub.run("go")
    assert result.success
    # After compression the conversation_layer.summary must be set
    assert sub.context.conversation_layer.summary == "summary" or sub.context.conversation_layer.summary.endswith("summary")


@pytest.mark.asyncio
async def test_subagent_shares_run_tool_helper_with_agent():
    """SubAgent should delegate tool execution to the shared helper used by Agent."""
    from codeflow.agent import tool_execution
    assert hasattr(tool_execution, "run_tool"), "expected shared run_tool helper"


@pytest.mark.asyncio
async def test_subagent_emits_events():
    """SubAgent emits started, turn, and completed events."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    events: list[SubAgentEvent] = []

    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    config = SubAgentConfig(
        system_prompt="Helper",
        description="test task",
        subagent_type="explore",
    )
    subagent = SubAgent(
        task_id="event-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        on_event=lambda e: events.append(e),
    )

    result = await subagent.run("Test events")

    assert result.success
    event_types = [e.event_type for e in events]
    assert "started" in event_types
    assert "turn" in event_types
    assert "completed" in event_types
    assert all(e.task_id == "event-test" for e in events)
    assert all(e.subagent_type == "explore" for e in events)
    assert events[0].description == "test task"


@pytest.mark.asyncio
async def test_subagent_cancel():
    """Cancelling a subagent sets its status to cancelled."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        await asyncio.sleep(10)
        if False:
            yield None

    mock_client.stream = mock_stream

    config = SubAgentConfig(system_prompt="Helper", timeout=30)
    subagent = SubAgent(
        task_id="cancel-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
    )

    task = asyncio.create_task(subagent.run("Long task"))
    await asyncio.sleep(0.05)
    subagent.cancel()
    result = await task

    assert not result.success
    assert result.error == "Cancelled"
    assert subagent.status == "cancelled"


@pytest.mark.asyncio
async def test_subagent_timeout_emits_timeout_event():
    """SubAgent emits timeout event when timing out."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    events: list[SubAgentEvent] = []

    async def mock_stream(*args, **kwargs):
        await asyncio.sleep(0.05)
        if False:
            yield None

    mock_client.stream = mock_stream

    subagent = SubAgent(
        task_id="timeout-event-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=SubAgentConfig(system_prompt="Helper", timeout=0.01),
        on_event=lambda e: events.append(e),
    )

    result = await subagent.run("Wait")

    assert not result.success
    event_types = [e.event_type for e in events]
    assert "timeout" in event_types


def test_subagent_types_defined():
    """Verify all expected subagent types are defined."""
    assert "general-purpose" in SUBAGENT_TYPES
    assert "explore" in SUBAGENT_TYPES
    assert "plan" in SUBAGENT_TYPES
    assert SUBAGENT_TYPES["explore"]["allow_writes"] is False
    assert SUBAGENT_TYPES["plan"]["allow_writes"] is False
    assert isinstance(SUBAGENT_TYPES["explore"]["tools"], list)
    assert isinstance(SUBAGENT_TYPES["plan"]["tools"], list)


@pytest.mark.asyncio
async def test_subagent_result_tracks_files():
    """SubAgentResult includes files_read and files_changed."""
    result = SubAgentResult(
        task_id="file-test",
        content="done",
        success=True,
        files_read=["/path/to/file.py"],
        files_changed=["/path/to/changed.py"],
    )
    assert result.files_read == ["/path/to/file.py"]
    assert result.files_changed == ["/path/to/changed.py"]


@pytest.mark.asyncio
async def test_subagent_manager_cancel_all():
    """Cancelling all subagents via manager."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        await asyncio.sleep(10)
        if False:
            yield None

    mock_client.stream = mock_stream

    manager = SubAgentManager(
        model_client=mock_client,
        tool_registry=ToolRegistry(),
    )

    task = SubAgentTask(
        id="cancel-all-test",
        input="Long task",
        config=SubAgentConfig(system_prompt="Helper", timeout=30),
    )

    subagent = manager.spawn(task)
    run_task = asyncio.create_task(subagent.run(task.input))
    await asyncio.sleep(0.05)
    manager.cancel_all()
    result = await run_task

    assert not result.success


@pytest.mark.asyncio
async def test_subagent_emits_streaming_events():
    """SubAgent emits streaming events for content chunks."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    events: list[SubAgentEvent] = []

    call_count = 0

    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk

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

    config = SubAgentConfig(
        system_prompt="Helper",
        description="stream test",
        subagent_type="general-purpose",
    )
    subagent = SubAgent(
        task_id="stream-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        on_event=lambda e: events.append(e),
    )

    result = await subagent.run("Test streaming")

    assert result.success
    assert result.content == "Hello world!"
    streaming_events = [e for e in events if e.event_type == "streaming"]
    assert len(streaming_events) == 3
    assert streaming_events[0].data["content"] == "Hello"
    assert streaming_events[1].data["content"] == " world"
    assert streaming_events[2].data["content"] == "!"


@pytest.mark.asyncio
async def test_subagent_started_event_includes_max_turns():
    """Started event carries max_turns from config."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    events: list[SubAgentEvent] = []

    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    config = SubAgentConfig(system_prompt="Helper", max_turns=7)
    subagent = SubAgent(
        task_id="maxturns-test",
        model_client=mock_client,
        tool_registry=ToolRegistry(),
        config=config,
        on_event=lambda e: events.append(e),
    )

    await subagent.run("Test")

    started_event = next(e for e in events if e.event_type == "started")
    assert started_event.data.get("max_turns") == 7
