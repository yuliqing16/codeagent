from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from codeflow.agent.subagent import SubAgent, SubAgentConfig, SubAgentResult
from codeflow.bootstrap import build_runtime
from codeflow.model.client import StreamChunk
from codeflow.tools.agent_tool import AgentTool


async def _make_stream_yield(*chunks: StreamChunk):
    for chunk in chunks:
        yield chunk


@pytest.mark.asyncio
async def test_agent_tool_runs_subagent():
    mock_agent = MagicMock()
    mock_agent.tools.list_names.return_value = []
    mock_agent.run_subagent_task = AsyncMock(return_value="SubAgent result\ncompleted")

    tool = AgentTool(mock_agent)
    result = await tool.execute(description="do something", prompt="do something")

    assert "SubAgent result" in result
    assert "completed" in result


@pytest.mark.asyncio
async def test_agent_tool_timeout_returns_error():
    mock_agent = MagicMock()
    mock_agent.tools.list_names.return_value = []
    mock_agent.run_subagent_task = AsyncMock(return_value="SubAgent failed: Timeout")

    tool = AgentTool(mock_agent)
    result = await tool.execute(description="do something", prompt="do something", timeout=0)

    lowered = result.lower()
    assert "error" in lowered or "timeout" in lowered or "failed" in lowered


@pytest.mark.asyncio
async def test_agent_tool_custom_system_prompt():
    mock_agent = MagicMock()
    mock_agent.tools.list_names.return_value = []
    mock_agent.run_subagent_task = AsyncMock(return_value="done")

    tool = AgentTool(mock_agent)

    await tool.execute(description="test task", prompt="test task", system_prompt="You are a specialist tester.")

    config = mock_agent.run_subagent_task.await_args.kwargs["config"]
    assert "specialist tester" in config.system_prompt


def test_agent_tool_openai_spec():
    mock_agent = MagicMock()
    tool = AgentTool(mock_agent)
    spec = tool.to_openai_spec()

    assert spec["function"]["name"] == "Agent"
    required = spec["function"]["parameters"]["required"]
    assert "description" in required
    assert "prompt" in required
    assert "allow_writes" in spec["function"]["parameters"]["properties"]
    assert "subagent_type" in spec["function"]["parameters"]["properties"]


@pytest.mark.asyncio
async def test_agent_tool_defaults_subagent_to_read_only_tools():
    mock_agent = MagicMock()
    mock_agent.run_subagent_task = AsyncMock(return_value="done")
    mock_agent.tools.list_names.return_value = ["Read", "Write", "Grep", "Verify", "Bash"]
    mock_agent.tools.get.side_effect = lambda name: _tool_stub(
        read_only=name in {"Read", "Grep"},
        runs_process=name in {"Verify", "Bash"},
        mutates_files=name == "Write",
    )

    await AgentTool(mock_agent).execute(description="inspect", prompt="inspect")

    config = mock_agent.run_subagent_task.await_args.kwargs["config"]
    assert "Write" not in config.tools
    assert set(config.tools) == {"Read", "Grep", "Verify"}


@pytest.mark.asyncio
async def test_agent_tool_filters_explicit_tools_without_write_permission():
    mock_agent = MagicMock()
    mock_agent.run_subagent_task = AsyncMock(return_value="done")
    mock_agent.tools.get.side_effect = lambda name: _tool_stub(
        read_only=name in {"Read", "Grep"},
        runs_process=name in {"Verify", "Bash"},
        mutates_files=name == "Write",
    )

    await AgentTool(mock_agent).execute(
        description="inspect",
        prompt="inspect",
        tools=["Read", "Write", "Bash", "Verify", "missing"],
    )

    config = mock_agent.run_subagent_task.await_args.kwargs["config"]
    assert set(config.tools) == {"Read", "Verify"}


@pytest.mark.asyncio
async def test_agent_tool_keeps_explicit_write_tools_when_write_permission_enabled():
    mock_agent = MagicMock()
    mock_agent.run_subagent_task = AsyncMock(return_value="done")
    mock_agent.tools.get.side_effect = lambda name: _tool_stub(
        read_only=name == "Read",
        runs_process=name == "Bash",
        mutates_files=name == "Write",
    )

    await AgentTool(mock_agent).execute(
        description="inspect",
        prompt="inspect",
        tools=["Read", "Write", "Bash"],
        allow_writes=True,
    )

    config = mock_agent.run_subagent_task.await_args.kwargs["config"]
    assert set(config.tools) == {"Read", "Write", "Bash"}


@pytest.mark.asyncio
async def test_agent_tool_explore_type_uses_read_only_tools():
    mock_agent = MagicMock()
    mock_agent.run_subagent_task = AsyncMock(return_value="done")
    mock_agent.tools.list_names.return_value = ["Read", "Write", "Grep", "Glob", "LS", "Bash"]
    mock_agent.tools.get.side_effect = lambda name: _tool_stub(
        read_only=name in {"Read", "Grep", "Glob", "LS"},
        runs_process=name == "Bash",
        mutates_files=name == "Write",
    )

    await AgentTool(mock_agent).execute(
        description="explore codebase",
        prompt="Find all Python files in the project",
        subagent_type="explore",
    )

    config = mock_agent.run_subagent_task.await_args.kwargs["config"]
    assert "Write" not in config.tools
    assert "Grep" in config.tools
    assert "Read" in config.tools


@pytest.mark.asyncio
async def test_agent_tool_plan_type_uses_planning_tools():
    mock_agent = MagicMock()
    mock_agent.run_subagent_task = AsyncMock(return_value="done")
    mock_agent.tools.list_names.return_value = ["Read", "Write", "Grep", "Glob", "LS", "Bash"]
    mock_agent.tools.get.side_effect = lambda name: _tool_stub(
        read_only=name in {"Read", "Grep", "Glob", "LS"},
        runs_process=name == "Bash",
        mutates_files=name == "Write",
    )

    await AgentTool(mock_agent).execute(
        description="plan implementation",
        prompt="Design the API for user management",
        subagent_type="plan",
    )

    config = mock_agent.run_subagent_task.await_args.kwargs["config"]
    assert "Write" not in config.tools
    assert "Bash" not in config.tools
    assert "Grep" in config.tools


@pytest.mark.asyncio
async def test_agent_tool_loads_nested_project_docs_into_subagent_context_only(tmp_path):
    settings = MagicMock()
    settings.model.base_url = "https://api.test.com/v1"
    settings.model.api_key = "test-key"
    settings.model.current_model = "gpt-4"
    settings.tools.shell.timeout = 5
    settings.tools.shell.blocked_commands = []

    (tmp_path / ".git").mkdir()
    nested = tmp_path / "src" / "feature"
    nested.mkdir(parents=True)
    (tmp_path / "AGENTS.md").write_text("root instructions", encoding="utf-8")
    (nested / "AGENTS.md").write_text("nested instructions", encoding="utf-8")
    target = nested / "module.py"
    target.write_text("print('x')\n", encoding="utf-8")

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))
    original_stream = runtime.model_client.stream
    call_count = 0
    captured_subagents = []

    async def mock_stream(*args, **kwargs):
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(
                tool_call={
                    "id": "read-1",
                    "name": "Read",
                    "arguments": f'{{"file_path":"{target}"}}',
                },
                finish_reason="tool_calls",
            )
            return
        yield StreamChunk(content="inspected", finish_reason="stop")

    runtime.model_client.stream = mock_stream
    original_init = SubAgent.__init__

    def _patched_init(self_sub, *args, **kwargs):
        result = original_init(self_sub, *args, **kwargs)
        captured_subagents.append(self_sub)
        return result

    import codeflow.agent.subagent as sa_mod
    original_sub_init = sa_mod.SubAgent.__init__
    sa_mod.SubAgent.__init__ = _patched_init
    try:
        result = await AgentTool(runtime.agent).execute(description="Inspect file", prompt="Inspect file")
    finally:
        sa_mod.SubAgent.__init__ = original_sub_init
        runtime.model_client.stream = original_stream

    assert "inspected" in result
    assert captured_subagents
    assert runtime.agent.context.project_docs_layer.get_doc("AGENTS.md") == "root instructions"
    assert runtime.agent.context.project_docs_layer.get_doc("src/feature/AGENTS.md") is None
    assert (
        captured_subagents[0].context.project_docs_layer.get_doc("src/feature/AGENTS.md")
        == "nested instructions"
    )


def _tool_stub(read_only=False, runs_process=False, mutates_files=False):
    tool = MagicMock()
    tool.read_only = read_only
    tool.runs_process = runs_process
    tool.mutates_files = mutates_files
    return tool
