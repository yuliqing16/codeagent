import pytest
from unittest.mock import AsyncMock, MagicMock
from codeflow.agent.core import Agent
from codeflow.agent.context import ContextManager
from codeflow.tools.registry import ToolRegistry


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
