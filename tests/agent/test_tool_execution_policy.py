import asyncio
import time
from unittest.mock import MagicMock

import pytest

from codeflow.agent.core import Agent
from codeflow.agent.tool_execution import run_tool
from codeflow.model.client import StreamChunk
from codeflow.tools.base import BaseTool


class SlowTool(BaseTool):
    name = "Slow"
    description = "Slow test tool"
    parameters = {"type": "object", "properties": {}}
    read_only = True

    async def execute(self):
        await asyncio.sleep(1)
        return "late"


class OrderedWriteTool(BaseTool):
    name = "OrderedWrite"
    description = "Mutating test tool"
    parameters = {
        "type": "object",
        "properties": {"label": {"type": "string"}, "delay": {"type": "number"}},
        "required": ["label"],
    }
    read_only = False
    mutates_files = True

    def __init__(self, events: list[str]):
        self.events = events

    async def execute(self, label: str, delay: float = 0.01):
        self.events.append(f"start:{label}")
        await asyncio.sleep(delay)
        self.events.append(f"end:{label}")
        return label


class ReadOnlyProbeTool(BaseTool):
    name = "ReadOnlyProbe"
    description = "Read-only probe tool"
    parameters = {
        "type": "object",
        "properties": {"label": {"type": "string"}, "delay": {"type": "number"}},
        "required": ["label"],
    }
    read_only = True

    def __init__(self, events: list[str]):
        self.events = events

    async def execute(self, label: str, delay: float = 0.05):
        self.events.append(f"start:{label}")
        await asyncio.sleep(delay)
        self.events.append(f"end:{label}")
        return label


@pytest.mark.asyncio
async def test_run_tool_applies_default_timeout_and_reports_tool_end():
    end_calls = []

    result = await run_tool(
        tool_call={"id": "call-1", "name": "Slow", "arguments": "{}"},
        tool_registry=_registry_with(SlowTool()),
        default_timeout_ms=25,
        on_tool_end=lambda name, result, elapsed_ms, call_id: end_calls.append(
            (name, result, elapsed_ms, call_id)
        ),
    )

    assert result.startswith("Error: Tool 'Slow' timed out after")
    assert end_calls
    assert end_calls[0][0] == "Slow"
    assert end_calls[0][1] == result
    assert end_calls[0][3] == "call-1"


@pytest.mark.asyncio
async def test_agent_serializes_mutating_tool_calls_from_same_model_turn():
    events: list[str] = []
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    call_count = 0

    async def stream(*args, **kwargs):
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_calls=[
                    {
                        "id": "w1",
                        "index": 0,
                        "name": "OrderedWrite",
                        "arguments": '{"label":"one","delay":0.05}',
                    },
                    {
                        "id": "w2",
                        "index": 1,
                        "name": "OrderedWrite",
                        "arguments": '{"label":"two","delay":0.01}',
                    },
                ],
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="done", finish_reason="stop")

    mock_client.stream = stream
    agent = Agent(model_client=mock_client)
    agent.tools.register(OrderedWriteTool(events))

    async for _ in agent.process("write twice"):
        pass

    assert events == ["start:one", "end:one", "start:two", "end:two"]


@pytest.mark.asyncio
async def test_agent_runs_read_only_tool_batches_concurrently():
    events: list[str] = []
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    call_count = 0

    async def stream(*args, **kwargs):
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_calls=[
                    {
                        "id": "r1",
                        "index": 0,
                        "name": "ReadOnlyProbe",
                        "arguments": '{"label":"one","delay":0.08}',
                    },
                    {
                        "id": "r2",
                        "index": 1,
                        "name": "ReadOnlyProbe",
                        "arguments": '{"label":"two","delay":0.08}',
                    },
                ],
                finish_reason="tool_calls",
            )
        else:
            yield StreamChunk(content="done", finish_reason="stop")

    mock_client.stream = stream
    agent = Agent(model_client=mock_client)
    agent.tools.register(ReadOnlyProbeTool(events))

    started = time.perf_counter()
    async for _ in agent.process("read twice"):
        pass
    elapsed = time.perf_counter() - started

    assert events[:2] == ["start:one", "start:two"]
    assert elapsed < 0.14


def _registry_with(tool: BaseTool):
    from codeflow.tools.registry import ToolRegistry

    registry = ToolRegistry()
    registry.register(tool)
    return registry
