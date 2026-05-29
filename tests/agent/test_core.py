import pytest
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import MagicMock
from codeflow.agent.core import Agent
from codeflow.agent.tool_execution import aggregate_tool_call_chunks, parse_tool_arguments
from codeflow.collaboration import CollaborationMode
from codeflow.model.client import OpenAIClient
from codeflow.skills.loader import SkillLoader
from codeflow.tools.base import BaseTool
from codeflow.tools.agent_tool import AgentTool


@pytest.mark.asyncio
async def test_agent_process_message():
    # Mock model client
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(content="Hello!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    # Create agent
    agent = Agent(model_client=mock_client)
    
    # Process message
    async for _ in agent.process("Hi"):
        pass
    
    assert len(agent.context.messages) == 2  # user + assistant


@pytest.mark.asyncio
async def test_agent_tool_call():
    from codeflow.tools.base import BaseTool
    
    class MockTool(BaseTool):
        name = "test_tool"
        description = "Test"
        parameters = {"type": "object", "properties": {}}
        
        async def execute(self):
            return "tool result"
    
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    call_count = 0
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(tool_call={"id": "1", "name": "test_tool", "arguments": "{}"})
        else:
            yield StreamChunk(content="Done!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    agent = Agent(model_client=mock_client)
    agent.tools.register(MockTool())
    
    async for _ in agent.process("Do something"):
        pass


@pytest.mark.asyncio
async def test_agent_records_usage_for_each_tool_turn_model_request(httpx_mock):
    class EchoTool(BaseTool):
        name = "echo"
        description = "Echo input"
        parameters = {
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
        }

        async def execute(self, message: str):
            return message

    httpx_mock.add_response(
        method="POST",
        url="https://api.test.com/v1/chat/completions",
        text="\n\n".join([
            (
                'data: {"choices":[{"delta":{"tool_calls":[{"id":"call_1",'
                '"index":0,"function":{"name":"echo","arguments":"{\\\\\\"message\\\\\\":'
                '\\\\\\"tool result\\\\\\"}"}}]},"finish_reason":"tool_calls"}],'
                '"usage":{"prompt_tokens":100,"completion_tokens":5,'
                '"prompt_tokens_details":{"cached_tokens":80}}}'
            ),
            "data: [DONE]",
        ]),
        headers={"content-type": "text/event-stream"},
    )
    httpx_mock.add_response(
        method="POST",
        url="https://api.test.com/v1/chat/completions",
        text="\n\n".join([
            'data: {"choices":[{"delta":{"content":"Done"},"finish_reason":null}]}',
            (
                'data: {"choices":[],"usage":{"prompt_tokens":150,'
                '"completion_tokens":7,"prompt_tokens_details":{"cached_tokens":120}}}'
            ),
            "data: [DONE]",
        ]),
        headers={"content-type": "text/event-stream"},
    )

    usage_records = []

    def record_usage(model_name, elapsed_ms, input_tokens, output_tokens, cached_input_tokens):
        usage_records.append(
            (model_name, input_tokens, output_tokens, cached_input_tokens)
        )

    client = OpenAIClient(
        base_url="https://api.test.com",
        api_key="test-key",
        usage_recorder=record_usage,
    )
    client.current_model = "test-model"
    agent = Agent(model_client=client)
    agent.tools.register(EchoTool())

    chunks = [chunk async for chunk in agent.process("Use the echo tool")]

    assert any(chunk.content == "Done" for chunk in chunks)
    assert usage_records == [
        ("test-model", 100, 5, 80),
        ("test-model", 150, 7, 120),
    ]
    await client.close()


@pytest.mark.asyncio
async def test_agent_tool_start_callback():
    """Test on_tool_start callback is invoked with correct parameters"""
    from codeflow.tools.base import BaseTool
    
    class MockTool(BaseTool):
        name = "echo"
        description = "Echo input"
        parameters = {
            "type": "object",
            "properties": {
                "message": {"type": "string"}
            }
        }
        
        async def execute(self, message: str):
            return message
    
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    start_calls = []
    
    def on_start(name, args, call_id):
        start_calls.append((name, args, call_id))
    
    call_count = 0
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(tool_call={"id": "call-123", "name": "echo", "arguments": '{"message": "hello"}'}, finish_reason="tool_calls")
        else:
            yield StreamChunk(content="Done!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    agent = Agent(model_client=mock_client, on_tool_start=on_start)
    agent.tools.register(MockTool())
    
    async for _ in agent.process("test"):
        pass
    
    assert len(start_calls) == 1
    assert start_calls[0][0] == "echo"
    assert start_calls[0][1] == {"message": "hello"}
    assert start_calls[0][2] == "call-123"


@pytest.mark.asyncio
async def test_agent_tool_end_callback():
    """Test on_tool_end callback is invoked with result and timing"""
    from codeflow.tools.base import BaseTool
    
    class MockTool(BaseTool):
        name = "echo"
        description = "Echo input"
        parameters = {"type": "object", "properties": {}}
        
        async def execute(self, **kwargs):
            return "result-data"
    
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    end_calls = []
    
    def on_end(name, result, elapsed_ms, call_id):
        end_calls.append((name, result, elapsed_ms, call_id))
    
    call_count = 0
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(tool_call={"id": "call-456", "name": "echo", "arguments": '{}'}, finish_reason="tool_calls")
        else:
            yield StreamChunk(content="Done!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    agent = Agent(model_client=mock_client, on_tool_end=on_end)
    agent.tools.register(MockTool())
    
    async for _ in agent.process("test"):
        pass
    
    assert len(end_calls) == 1
    assert end_calls[0][0] == "echo"
    assert end_calls[0][1] == "result-data"
    assert end_calls[0][2] > 0  # elapsed_ms should be positive
    assert end_calls[0][3] == "call-456"


def test_agent_skill_tool_registration():
    """Test that skill tools are automatically registered in Agent"""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    agent = Agent(model_client=mock_client)

    assert "Skill" in agent.tools.list_names()
    assert agent.tools.get("Skill").agent == agent


@pytest.mark.asyncio
async def test_brainstorming_skill_activation_injects_guidance_without_running_subagent():
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    stream_calls = 0

    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk

        nonlocal stream_calls
        stream_calls += 1
        yield StreamChunk(content="subagent result", finish_reason="stop")

    mock_client.stream = mock_stream

    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "brainstorming"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("""---
name: brainstorming
description: Brainstorming Ideas Into Designs
---
Brainstorming Ideas Into Designs prompt
""")
        skill_loader = SkillLoader()
        skill_loader.add_search_path(Path(tmpdir))
        skill_loader.load_all()
        agent = Agent(model_client=mock_client, skills=skill_loader)

        result = await agent.execute_skill("brainstorming", "Plan MCP support")

        assert result == "Skill prompt injected into context"
        assert stream_calls == 0
        assert any(
            "Brainstorming Ideas Into Designs" in overlay
            for overlay in agent.context.system_overlays
        )


@pytest.mark.asyncio
async def test_agent_process_includes_extra_system_prompts():
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    captured_messages = []

    async def mock_stream(messages, tools=None, model=None):
        from codeflow.model.client import StreamChunk

        captured_messages.append(messages)
        yield StreamChunk(content="Planned", finish_reason="stop")

    mock_client.stream = mock_stream

    agent = Agent(model_client=mock_client)

    async for _ in agent.process("Plan this", system_prompts=["PLAN MODE RULES"]):
        pass

    assert captured_messages
    system_contents = [
        message["content"]
        for message in captured_messages[0]
        if message["role"] == "system"
    ]
    assert any("PLAN MODE RULES" in content for content in system_contents)


@pytest.mark.asyncio
async def test_agent_process_filters_tools_per_request():
    class MockReadTool(BaseTool):
        name = "Read"
        description = "Read file"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            return "read"

    class MockWriteTool(BaseTool):
        name = "Write"
        description = "Write file"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            return "write"

    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    captured_tool_names = []

    async def mock_stream(messages, tools=None, model=None):
        from codeflow.model.client import StreamChunk

        captured_tool_names.append(
            [tool["function"]["name"] for tool in tools or []]
        )
        yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    agent = Agent(model_client=mock_client)
    agent.tools.register(MockReadTool())
    agent.tools.register(MockWriteTool())

    async for _ in agent.process("Plan this", allowed_tools={"Read"}):
        pass

    assert captured_tool_names == [["Read"]]


@pytest.mark.asyncio
async def test_agent_rejects_tool_call_blocked_by_request_filter():
    class MockReadTool(BaseTool):
        name = "Read"
        description = "Read file"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            return "read"

    class MockWriteTool(BaseTool):
        name = "Write"
        description = "Write file"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            raise AssertionError("filtered-out tool should not execute")

    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    call_count = 0

    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk

        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_call={
                    "id": "call-1",
                    "name": "Write",
                    "arguments": "{}",
                },
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    agent = Agent(model_client=mock_client)
    agent.tools.register(MockReadTool())
    agent.tools.register(MockWriteTool())

    async for _ in agent.process("Plan this", allowed_tools={"Read"}):
        pass

    tool_messages = [message for message in agent.context.messages if message.role == "tool"]
    assert len(tool_messages) == 1
    assert "not allowed" in (tool_messages[0].content or "").lower()


@pytest.mark.asyncio
async def test_agent_mode_change_persists_and_filters_subsequent_turns():
    class EnterPlanModeTool(BaseTool):
        name = "EnterPlanMode"
        description = "Enter plan mode"
        parameters = {"type": "object", "properties": {}}

        def __init__(self, agent):
            self.agent = agent

        async def execute(self, **kwargs):
            self.agent.set_collaboration_mode(CollaborationMode.PLAN)
            return "entered plan"

    class ReadTool(BaseTool):
        name = "Read"
        description = "Read"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            return "read"

    class WriteTool(BaseTool):
        name = "Write"
        description = "Write"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            return "write"

    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    captured_tool_names = []
    call_count = 0

    async def mock_stream(messages, tools=None, model=None):
        from codeflow.model.client import StreamChunk

        nonlocal call_count
        captured_tool_names.append([tool["function"]["name"] for tool in tools or []])
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_call={"id": "call-plan", "name": "EnterPlanMode", "arguments": "{}"},
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    agent = Agent(model_client=mock_client)
    agent.tools.register(EnterPlanModeTool(agent))
    agent.tools.register(ReadTool())
    agent.tools.register(WriteTool())

    async for _ in agent.process("switch to plan"):
        pass
    async for _ in agent.process("stay in plan"):
        pass

    assert "EnterPlanMode" in captured_tool_names[0]
    assert "Write" in captured_tool_names[0]
    assert "Read" in captured_tool_names[1]
    assert "Write" not in captured_tool_names[1]
    assert "Write" not in captured_tool_names[2]


def test_agent_mode_change_invokes_callback():
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    changes = []

    agent = Agent(
        model_client=mock_client,
        on_collaboration_mode_change=changes.append,
    )

    agent.set_collaboration_mode(CollaborationMode.PLAN)

    assert agent.collaboration_mode is CollaborationMode.PLAN
    assert changes == [CollaborationMode.PLAN]


@pytest.mark.asyncio
async def test_agent_executes_multiple_tool_calls_in_order():
    execution_order = []

    class ReadTool(BaseTool):
        name = "Read"
        description = "Read file"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            execution_order.append("Read")
            return "read"

    class WriteTool(BaseTool):
        name = "Write"
        description = "Write file"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            execution_order.append("Write")
            return "write"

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
                    {"id": "call-1", "index": 0, "name": "Read", "arguments": "{}"},
                    {"id": "call-2", "index": 1, "name": "Write", "arguments": "{}"},
                ],
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    agent = Agent(model_client=mock_client)
    agent.tools.register(ReadTool())
    agent.tools.register(WriteTool())

    async for _ in agent.process("Do two things"):
        pass

    assert execution_order == ["Read", "Write"]


def test_aggregate_tool_call_chunks_merges_indexed_fragments_in_order():
    tool_calls = aggregate_tool_call_chunks([
        {"index": 1, "id": "call-2", "name": "Write", "arguments": '{"path":'},
        {"index": 0, "id": "call-1", "name": "Read", "arguments": '{"file_path":'},
        {"index": 1, "arguments": '"/tmp/b"}'},
        {"index": 0, "arguments": '"/tmp/a"}'},
    ])

    assert tool_calls == [
        {"id": "call-1", "name": "Read", "arguments": '{"file_path":"/tmp/a"}'},
        {"id": "call-2", "name": "Write", "arguments": '{"path":"/tmp/b"}'},
    ]


def test_parse_tool_arguments_returns_error_for_invalid_json():
    args, error = parse_tool_arguments("Read", '{invalid')

    assert args is None
    assert error == "Error: Invalid JSON arguments for Read: {invalid"


@pytest.mark.asyncio
async def test_skill_activation_does_not_insert_system_message_between_tool_call_and_result():
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    captured_messages = []
    call_count = 0

    async def mock_stream(messages, tools=None, model=None):
        from codeflow.model.client import StreamChunk

        nonlocal call_count
        captured_messages.append(messages)
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_call={
                    "id": "call-skill",
                    "name": "Skill",
                    "arguments": '{"name":"verification-before-completion","action":"activate"}',
                },
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="Done", finish_reason="stop")

    mock_client.stream = mock_stream

    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "verification-before-completion"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("""---
name: verification-before-completion
description: Verification Before Completion skill
---
Verification Before Completion
""")
        skill_loader = SkillLoader()
        skill_loader.add_search_path(Path(tmpdir))
        skill_loader.load_all()
        agent = Agent(model_client=mock_client, skills=skill_loader)

        async for _ in agent.process("Use a skill"):
            pass

        assert len(captured_messages) == 2
        second_request = captured_messages[1]
        assistant_index = next(
            index
            for index, message in enumerate(second_request)
            if message["role"] == "assistant" and message.get("tool_calls")
        )
        tool_index = next(
            index
            for index, message in enumerate(second_request)
            if message["role"] == "tool" and message.get("tool_call_id") == "call-skill"
        )

        assert assistant_index < tool_index
        assert not any(
            message["role"] == "system"
            for message in second_request[assistant_index + 1 : tool_index]
        )
        assert any(
            message["role"] == "system"
            and "Verification Before Completion" in message.get("content", "")
            for message in second_request[:assistant_index]
        )


@pytest.mark.asyncio
async def test_agent_cancel_during_stream_stops_immediately():
    """When cancel() is called mid-stream, agent must stop yielding new content."""
    import asyncio as _asyncio
    from codeflow.model.client import StreamChunk

    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    cancelled = {"emitted": 0}

    async def mock_stream(*args, **kwargs):
        for i in range(20):
            cancelled["emitted"] += 1
            yield StreamChunk(content=f"chunk{i} ")
            await _asyncio.sleep(0)

    mock_client.stream = mock_stream

    agent = Agent(model_client=mock_client)

    received = []
    async def consume():
        async for chunk in agent.process("hi"):
            received.append(chunk.content)
            if len(received) == 3:
                agent.cancel()

    await consume()

    # Should stop near the cancel point, not consume all 20 chunks
    assert len(received) < 20
    assert any("cancelled" in c.lower() for c in received) or any(
        c is not None and "cancelled" in c for c in received
    ) or len(received) <= 6


@pytest.mark.asyncio
async def test_agent_executes_tool_calls_concurrently():
    """Independent read-only tool calls in the same turn should run concurrently."""
    import asyncio as _asyncio
    from codeflow.model.client import StreamChunk

    started_at: dict[str, float] = {}
    finished_at: dict[str, float] = {}

    class SlowTool(BaseTool):
        name = "slow"
        read_only = True
        description = "Slow tool"
        parameters = {"type": "object", "properties": {}}

        async def execute(self, **kwargs):
            tag = kwargs.get("tag", "x")
            started_at[tag] = _asyncio.get_event_loop().time()
            await _asyncio.sleep(0.1)
            finished_at[tag] = _asyncio.get_event_loop().time()
            return f"done-{tag}"

    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    call_count = 0

    async def mock_stream(*args, **kwargs):
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_calls=[
                    {"id": "a", "index": 0, "name": "slow", "arguments": '{"tag":"a"}'},
                    {"id": "b", "index": 1, "name": "slow", "arguments": '{"tag":"b"}'},
                    {"id": "c", "index": 2, "name": "slow", "arguments": '{"tag":"c"}'},
                ],
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="done", finish_reason="stop")

    mock_client.stream = mock_stream

    agent = Agent(model_client=mock_client)
    agent.tools.register(SlowTool())

    start = _asyncio.get_event_loop().time()
    async for _ in agent.process("run them"):
        pass
    elapsed = _asyncio.get_event_loop().time() - start

    # Sequential would take ~0.3s; concurrent should be ~0.1s
    assert elapsed < 0.25, f"tool calls did not run concurrently: {elapsed}s"
    assert set(started_at.keys()) == {"a", "b", "c"}


@pytest.mark.asyncio
@pytest.mark.skip(reason="AgentTool now delegates to SubAgentSystem (async background dispatch); this test needs rewriting for v2 architecture")
async def test_agent_executes_read_only_agent_tool_calls_concurrently():
    """Default Agent subagents should run concurrently when they cannot write."""
    events: list[str] = []
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    top_level_calls = 0

    async def mock_stream(messages, tools=None, model=None):
        from codeflow.model.client import StreamChunk

        nonlocal top_level_calls
        last_user = next(
            (
                message.get("content", "")
                for message in reversed(messages)
                if message.get("role") == "user"
            ),
            "",
        )
        if last_user == "dispatch subagents":
            if top_level_calls == 0:
                top_level_calls += 1
                yield StreamChunk(
                    tool_calls=[
                        {
                            "id": "agent-a",
                            "index": 0,
                            "name": "Agent",
                            "arguments": '{"description":"task-one","prompt":"task-one"}',
                        },
                        {
                            "id": "agent-b",
                            "index": 1,
                            "name": "Agent",
                            "arguments": '{"description":"task-two","prompt":"task-two"}',
                        },
                    ],
                    finish_reason="tool_calls",
                )
            else:
                yield StreamChunk(content="done", finish_reason="stop")
            return

        events.append(f"start:{last_user}")
        await asyncio.sleep(0.08)
        events.append(f"end:{last_user}")
        yield StreamChunk(content=f"{last_user} complete", finish_reason="stop")

    mock_client.stream = mock_stream
    agent = Agent(model_client=mock_client)
    agent.tools.register(AgentTool(agent))

    async for _ in agent.process("dispatch subagents"):
        pass

    assert events[:2] == ["start:task-one", "start:task-two"]
    assert events.index("start:task-two") < events.index("end:task-one")


@pytest.mark.asyncio
async def test_agent_handles_empty_stream_without_nameerror():
    """Empty stream (no chunks at all) must not raise NameError on ordered_tool_calls."""
    mock_client = MagicMock()
    mock_client.current_model = "test-model"

    async def mock_stream(*args, **kwargs):
        if False:
            yield  # pragma: no cover

    mock_client.stream = mock_stream

    agent = Agent(model_client=mock_client)

    # Should not raise
    async for _ in agent.process("hi"):
        pass
