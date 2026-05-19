import pytest
import tempfile
from pathlib import Path
from unittest.mock import MagicMock
from codeflow.agent.core import Agent
from codeflow.agent.tool_execution import aggregate_tool_call_chunks, parse_tool_arguments
from codeflow.skills.loader import SkillLoader
from codeflow.tools.base import BaseTool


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
