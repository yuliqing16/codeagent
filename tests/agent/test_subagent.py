import pytest
from unittest.mock import MagicMock, AsyncMock
from codeflow.agent.subagent import (
    SubAgent, SubAgentManager, SubAgentTask, SubAgentConfig, SubAgentResult
)
from codeflow.tools.registry import ToolRegistry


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
    
    await manager.run_single(task)
    
    status = manager.get_status()
    assert "status-test" in status
    assert status["status-test"] == "completed"
