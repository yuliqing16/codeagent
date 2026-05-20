from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from codeflow.agent.subagent import SubAgent, SubAgentConfig, SubAgentResult
from codeflow.model.client import StreamChunk
from codeflow.tools.agent_tool import AgentTool


async def _make_stream_yield(*chunks: StreamChunk):
    for chunk in chunks:
        yield chunk


@pytest.mark.asyncio
async def test_agent_tool_runs_subagent():
    chunks = [
        StreamChunk(content="SubAgent result", tool_call=None, tool_calls=None, finish_reason="stop", reasoning_content=None),
    ]

    mock_client = AsyncMock()
    mock_client.stream = MagicMock(return_value=_make_stream_yield(*chunks))

    mock_registry = MagicMock()

    mock_agent = MagicMock()
    mock_agent.model_client = mock_client
    mock_agent.tools = mock_registry

    tool = AgentTool(mock_agent)
    result = await tool.execute(task="do something")

    assert "SubAgent result" in result
    assert "completed" in result


@pytest.mark.asyncio
async def test_agent_tool_timeout_returns_error():
    async def _hang(*args, **kwargs):
        await asyncio.sleep(10)
        yield StreamChunk(content="never", tool_call=None, tool_calls=None, finish_reason="stop", reasoning_content=None)

    mock_client = AsyncMock()
    mock_client.stream = MagicMock(return_value=_hang())

    mock_registry = MagicMock()

    mock_agent = MagicMock()
    mock_agent.model_client = mock_client
    mock_agent.tools = mock_registry

    tool = AgentTool(mock_agent)
    result = await tool.execute(task="do something", timeout=0)

    lowered = result.lower()
    assert "error" in lowered or "timeout" in lowered or "failed" in lowered


@pytest.mark.asyncio
async def test_agent_tool_custom_system_prompt():
    captured_prompts = []

    original_init = SubAgent.__init__

    def _patched_init(self_sub, *args, **kwargs):
        config = kwargs.get("config", args[3] if len(args) > 3 else None)
        captured_prompts.append(config.system_prompt)
        return original_init(self_sub, *args, **kwargs)

    chunks = [
        StreamChunk(content="done", tool_call=None, tool_calls=None, finish_reason="stop", reasoning_content=None),
    ]

    mock_client = AsyncMock()
    mock_client.stream = MagicMock(return_value=_make_stream_yield(*chunks))

    mock_registry = MagicMock()
    mock_agent = MagicMock()
    mock_agent.model_client = mock_client
    mock_agent.tools = mock_registry

    tool = AgentTool(mock_agent)

    import codeflow.agent.subagent as sa_mod
    original_sub_init = sa_mod.SubAgent.__init__
    sa_mod.SubAgent.__init__ = _patched_init
    try:
        await tool.execute(task="test task", system_prompt="You are a specialist tester.")
    finally:
        sa_mod.SubAgent.__init__ = original_sub_init

    assert any("specialist tester" in p for p in captured_prompts)


def test_agent_tool_openai_spec():
    mock_agent = MagicMock()
    tool = AgentTool(mock_agent)
    spec = tool.to_openai_spec()

    assert spec["function"]["name"] == "Agent"
    assert "task" in spec["function"]["parameters"]["required"]
