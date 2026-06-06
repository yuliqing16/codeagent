"""Tests for the AgentTool (subagent dispatch)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from codeflow.agent.subagent.types import AgentRoleConfig, SubAgentResult
from codeflow.agent.subagent.thread import SubAgentThread
from codeflow.agent.subagent.manager import SubAgentSystem
from codeflow.agent.subagent.role import AgentRoleLoader
from codeflow.bootstrap import build_runtime
from codeflow.model.client import StreamChunk
from codeflow.tools.agent_tool import AgentTool, SpawnAgentTool, WaitAgentsTool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _tool_stub(read_only=False, runs_process=False, mutates_files=False):
    tool = MagicMock()
    tool.read_only = read_only
    tool.runs_process = runs_process
    tool.mutates_files = mutates_files
    return tool


# ---------------------------------------------------------------------------
# AgentTool with a mocked SubAgentSystem
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agent_tool_runs_subagent():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t1"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t1", content="SubAgent result\ncompleted", success=True,
    ))

    tool = AgentTool(mock_system)
    result = await tool.execute(description="do something", prompt="do something")

    assert "SubAgent result" in result
    assert "completed" in result


@pytest.mark.asyncio
async def test_agent_tool_timeout_returns_error():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t2"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t2", content="", success=False, error="Timeout",
    ))

    tool = AgentTool(mock_system)
    result = await tool.execute(description="do something", prompt="do something")

    lowered = result.lower()
    assert "error" in lowered or "timeout" in lowered or "failed" in lowered


@pytest.mark.asyncio
async def test_agent_tool_custom_system_prompt():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t3"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t3", content="done", success=True,
    ))

    tool = AgentTool(mock_system)
    await tool.execute(description="test task", prompt="test task", system_prompt="You are a specialist tester.")

    spawn_kwargs = mock_system.spawn.await_args.kwargs
    assert "instructions" in spawn_kwargs
    assert "specialist tester" in spawn_kwargs["instructions"]


def test_agent_tool_openai_spec():
    mock_system = MagicMock(spec=SubAgentSystem)
    tool = AgentTool(mock_system)
    spec = tool.to_openai_spec()

    assert spec["function"]["name"] == "Agent"
    required = spec["function"]["parameters"]["required"]
    assert "description" in required
    assert "prompt" in required
    assert "allow_writes" in spec["function"]["parameters"]["properties"]
    assert "subagent_type" in spec["function"]["parameters"]["properties"]


def test_agent_tool_description_routes_background_parallelism_to_spawn_tools():
    mock_system = MagicMock(spec=SubAgentSystem)
    tool = AgentTool(mock_system)

    description = tool.description.lower()

    assert "synchronous" in description
    assert "spawn_agent" in description
    assert "wait_agents" in description
    assert "background" in description


@pytest.mark.asyncio
async def test_agent_tool_defaults_to_general_purpose():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t4"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t4", content="done", success=True,
    ))

    tool = AgentTool(mock_system)
    await tool.execute(description="inspect", prompt="inspect")

    spawn_args = mock_system.spawn.await_args
    assert spawn_args.kwargs.get("agent_type") == "general-purpose" or spawn_args[1].get("agent_type") == "general-purpose"


@pytest.mark.asyncio
async def test_agent_tool_does_not_override_settings_subagent_limits_by_default():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t-default-limits"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t-default-limits", content="done", success=True,
    ))

    tool = AgentTool(mock_system)
    await tool.execute(description="inspect", prompt="inspect")

    spawn_kwargs = mock_system.spawn.await_args.kwargs
    assert "max_turns" not in spawn_kwargs
    assert "timeout" not in spawn_kwargs
    mock_system.wait_completion.assert_awaited_once_with("t-default-limits", timeout=1800)


@pytest.mark.asyncio
async def test_agent_tool_passes_explicit_tools_and_allow_writes():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t5"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t5", content="done", success=True,
    ))

    tool = AgentTool(mock_system)
    await tool.execute(
        description="inspect",
        prompt="inspect",
        tools=["Read", "Grep"],
        allow_writes=True,
    )

    spawn_kwargs = mock_system.spawn.await_args.kwargs
    assert spawn_kwargs.get("tools") == ["Read", "Grep"]
    assert spawn_kwargs.get("allow_writes") is True


@pytest.mark.asyncio
async def test_agent_tool_explicitly_disables_writes_by_default():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t-readonly"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t-readonly", content="done", success=True,
    ))

    tool = AgentTool(mock_system)
    await tool.execute(description="inspect", prompt="inspect", model="child-model")

    spawn_kwargs = mock_system.spawn.await_args.kwargs
    assert spawn_kwargs.get("allow_writes") is False
    assert spawn_kwargs.get("model") == "child-model"


@pytest.mark.asyncio
async def test_agent_tool_explore_type():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t6"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t6", content="done", success=True,
    ))

    tool = AgentTool(mock_system)
    await tool.execute(
        description="explore codebase",
        prompt="Find all Python files in the project",
        subagent_type="explore",
    )

    spawn_args = mock_system.spawn.await_args
    agent_type = spawn_args.kwargs.get("agent_type") or spawn_args[1].get("agent_type")
    assert agent_type == "explore"


@pytest.mark.asyncio
async def test_agent_tool_plan_type():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "t7"
    mock_system.spawn = AsyncMock(return_value=mock_handle)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="t7", content="done", success=True,
    ))

    tool = AgentTool(mock_system)
    await tool.execute(
        description="plan implementation",
        prompt="Design the API for user management",
        subagent_type="plan",
    )

    spawn_args = mock_system.spawn.await_args
    agent_type = spawn_args.kwargs.get("agent_type") or spawn_args[1].get("agent_type")
    assert agent_type == "plan"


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
    original_init = SubAgentThread.__init__

    def _patched_init(self_sub, *args, **kwargs):
        result = original_init(self_sub, *args, **kwargs)
        captured_subagents.append(self_sub)
        return result

    import codeflow.agent.subagent.thread as thread_mod
    original_sub_init = thread_mod.SubAgentThread.__init__
    thread_mod.SubAgentThread.__init__ = _patched_init
    try:
        result = await AgentTool(runtime.agent.subagent_system).execute(description="Inspect file", prompt="Inspect file")
    finally:
        thread_mod.SubAgentThread.__init__ = original_sub_init
        runtime.model_client.stream = mock_stream

    assert "inspected" in result
    assert captured_subagents
    assert runtime.agent.context.project_docs_layer.get_doc("AGENTS.md") == "root instructions"
    assert runtime.agent.context.project_docs_layer.get_doc("src/feature/AGENTS.md") is None
    assert (
        captured_subagents[0].context.project_docs_layer.get_doc("src/feature/AGENTS.md")
        == "nested instructions"
    )


def test_subagent_tool_registry_excludes_parent_skill_tool_and_isolates_todo(tmp_path):
    settings = MagicMock()
    settings.model.base_url = "https://api.test.com/v1"
    settings.model.api_key = "test-key"
    settings.model.current_model = "gpt-4"
    settings.tools.shell.timeout = 5
    settings.tools.shell.blocked_commands = []

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))
    parent_todo = runtime.agent.tools.get("TodoWrite")
    assert parent_todo is not None
    parent_todo._todos.append(MagicMock(id="1", content="parent", status="pending"))

    sub_context = runtime.agent._create_subagent_context()
    sub_registry = runtime.agent._create_subagent_tool_registry(sub_context)
    child_todo = sub_registry.get("TodoWrite")

    assert sub_registry.get("Skill") is None
    assert child_todo is not None
    assert child_todo is not parent_todo
    assert child_todo._todos == []
    assert child_todo._todos is not parent_todo._todos


def test_agent_tool_is_parallel_safe_when_read_only():
    mock_system = MagicMock(spec=SubAgentSystem)
    tool = AgentTool(mock_system)

    # Default (no allow_writes) should be parallel safe
    assert tool.is_parallel_safe() is True
    assert tool.is_parallel_safe({}) is True

    # With allow_writes it should NOT be parallel safe
    assert tool.is_parallel_safe({"allow_writes": True}) is False
    assert tool.is_parallel_safe({"allow_writes": False}) is True


@pytest.mark.asyncio
async def test_spawn_agent_tool_starts_background_subagent_with_read_only_default():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "bg-1"
    mock_handle.path = "bg-1"
    mock_handle.status.value = "running"
    mock_system.spawn = AsyncMock(return_value=mock_handle)

    tool = SpawnAgentTool(mock_system)
    result = await tool.execute(message="inspect", model="child-model")

    assert "bg-1" in result
    spawn_kwargs = mock_system.spawn.await_args.kwargs
    assert spawn_kwargs["agent_type"] == "general-purpose"
    assert spawn_kwargs["model"] == "child-model"
    assert spawn_kwargs["allow_writes"] is False
    assert tool.is_parallel_safe({"allow_writes": True}) is False
    assert tool.is_parallel_safe({"allow_writes": False}) is True


@pytest.mark.asyncio
async def test_spawn_agent_tool_accepts_agent_tool_style_aliases():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_handle = MagicMock()
    mock_handle.task_id = "bg-2"
    mock_handle.path = "bg-2"
    mock_handle.status.value = "running"
    mock_system.spawn = AsyncMock(return_value=mock_handle)

    tool = SpawnAgentTool(mock_system)
    result = await tool.execute(
        description="inspect model layer",
        message="inspect",
        subagent_type="explore",
    )

    assert "bg-2" in result
    spawn_kwargs = mock_system.spawn.await_args.kwargs
    assert spawn_kwargs["agent_type"] == "explore"
    assert spawn_kwargs["allow_writes"] is False


@pytest.mark.asyncio
async def test_wait_agents_tool_returns_subagent_results():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="bg-1",
        content="done",
        success=True,
    ))

    tool = WaitAgentsTool(mock_system)
    result = await tool.execute(targets=["bg-1"], timeout=1)

    assert "bg-1" in result
    assert "done" in result
    mock_system.wait_completion.assert_awaited_once_with("bg-1", timeout=1)


@pytest.mark.asyncio
async def test_wait_agents_tool_empty_targets_waits_active_subagents():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_system.list_waitable_task_ids.return_value = ["bg-1", "bg-2"]
    mock_system.wait_completion = AsyncMock(side_effect=[
        SubAgentResult(task_id="bg-1", content="first done", success=True),
        SubAgentResult(task_id="bg-2", content="second done", success=True),
    ])

    tool = WaitAgentsTool(mock_system)
    result = await tool.execute(targets=[], timeout=1)

    assert "bg-1" in result
    assert "first done" in result
    assert "bg-2" in result
    assert "second done" in result
    assert mock_system.wait_completion.await_args_list[0].args == ("bg-1",)
    assert mock_system.wait_completion.await_args_list[0].kwargs == {"timeout": 1}
    assert mock_system.wait_completion.await_args_list[1].args == ("bg-2",)
    assert mock_system.wait_completion.await_args_list[1].kwargs == {"timeout": 1}


@pytest.mark.asyncio
async def test_wait_agents_tool_uses_settings_subagent_timeout_by_default():
    mock_system = MagicMock(spec=SubAgentSystem)
    mock_system.default_timeout = 1800
    mock_system.wait_completion = AsyncMock(return_value=SubAgentResult(
        task_id="bg-1",
        content="done",
        success=True,
    ))

    tool = WaitAgentsTool(mock_system)
    await tool.execute(targets=["bg-1"])

    mock_system.wait_completion.assert_awaited_once_with("bg-1", timeout=1800)


def test_runtime_registers_codex_style_subagent_tools(tmp_path):
    settings = MagicMock()
    settings.model.base_url = "https://api.test.com/v1"
    settings.model.api_key = "test-key"
    settings.model.current_model = "gpt-4"
    settings.tools.shell.timeout = 5
    settings.tools.shell.blocked_commands = []

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))

    assert runtime.tools.get("Agent") is not None
    assert runtime.tools.get("spawn_agent") is not None
    assert runtime.tools.get("wait_agents") is not None
    assert runtime.tools.get("send_message") is not None
    assert runtime.tools.get("followup_task") is not None
    assert runtime.tools.get("close_agent") is not None
    assert runtime.tools.get("list_agents") is not None
