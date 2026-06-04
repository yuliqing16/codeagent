from pathlib import Path
from unittest.mock import MagicMock

import pytest

from codeflow.bootstrap import build_runtime
from codeflow.config.settings import (
    AgentSettings,
    ModelSettings,
    RetrySettings,
    Settings,
    ShellToolSettings,
    SubAgentSettings,
    ToolSettings,
)


def _tool_names(registry) -> list[str]:
    return sorted(registry.list_names())


def test_build_runtime_registers_expected_tools_and_shared_tracker(tmp_path: Path):
    settings = MagicMock()
    settings.model.base_url = "https://api.test.com/v1"
    settings.model.api_key = "test-key"
    settings.model.current_model = "gpt-4"
    settings.tools.shell.timeout = 5
    settings.tools.shell.blocked_commands = ["rm -rf /"]

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))

    assert set(_tool_names(runtime.tools)) >= {
        "Agent",
        "AskUserQuestion",
        "Bash",
        "Diff",
        "EnterPlanMode",
        "ExitPlanMode",
        "Format",
        "Glob",
        "Grep",
        "LS",
        "Monitor",
        "PatchApply",
        "Read",
        "RepoMap",
        "RevertOwnChanges",
        "Skill",
        "TodoWrite",
        "Verify",
        "WebFetch",
        "WebSearch",
        "Write",
    }

    read_tool = runtime.tools.get("Read")
    write_tool = runtime.tools.get("Write")
    assert read_tool.read_tracker is write_tool.read_tracker
    assert runtime.baseline is read_tool.baseline
    assert runtime.baseline is write_tool.baseline
    assert runtime.baseline is runtime.tools.get("Diff").baseline


def test_build_runtime_loads_project_agents_doc(tmp_path: Path):
    settings = MagicMock()
    settings.model.base_url = "https://api.test.com/v1"
    settings.model.api_key = "test-key"
    settings.model.current_model = "gpt-4"
    settings.tools.shell.timeout = 5
    settings.tools.shell.blocked_commands = []

    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text("project instructions")

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))

    assert runtime.agent.context.project_docs_layer.get_doc("AGENTS.md") == "project instructions"


@pytest.mark.asyncio
async def test_runtime_file_tools_load_nested_agents_doc(tmp_path: Path):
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
    read_tool = runtime.tools.get("Read")
    assert read_tool is not None

    result = await read_tool.execute(file_path=str(target))

    assert "print" in result
    assert runtime.agent.context.project_docs_layer.get_doc("AGENTS.md") == "root instructions"
    assert (
        runtime.agent.context.project_docs_layer.get_doc("src/feature/AGENTS.md")
        == "nested instructions"
    )


def test_build_runtime_applies_retry_and_agent_settings(tmp_path: Path):
    settings = Settings(
        model=ModelSettings(
            base_url="https://api.test.com/v1",
            api_key="test-key",
            current_model="unknown-model",
        ),
        agent=AgentSettings(
            max_context_tokens=12345,
            auto_compress=False,
            compress_threshold=0.7,
            warn_threshold=0.6,
            prune_protect_tokens=111,
            prune_minimum_tokens=222,
        ),
        tools=ToolSettings(shell=ShellToolSettings(timeout=5, blocked_commands=[])),
        retry=RetrySettings(max_attempts=2, initial_wait=0.25, jitter=0),
    )

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))

    assert runtime.model_client.retry_settings.max_attempts == 2
    assert runtime.model_client.retry_settings.initial_wait == 0.25
    assert runtime.agent._auto_compress is False
    assert runtime.agent.context.max_tokens == 12345
    assert runtime.agent.context.compress_threshold == 0.7
    assert runtime.agent.context.warn_threshold == 0.6
    assert runtime.agent.context.prune_protect_tokens == 111
    assert runtime.agent.context.prune_minimum_tokens == 222


def test_build_runtime_applies_subagent_limits_through_agent_initializer(tmp_path: Path):
    settings = Settings(
        model=ModelSettings(
            base_url="https://api.test.com/v1",
            api_key="test-key",
            current_model="unknown-model",
        ),
        tools=ToolSettings(shell=ShellToolSettings(timeout=5, blocked_commands=[])),
        subagent=SubAgentSettings(max_threads=2, max_depth=3),
    )

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))

    registry = runtime.agent.subagent_system._registry
    assert registry.max_threads == 2
    assert registry.max_depth == 3


def test_build_runtime_wires_verification_tracker(tmp_path: Path):
    settings = Settings(
        model=ModelSettings(
            base_url="https://api.test.com/v1",
            api_key="test-key",
            current_model="unknown-model",
        ),
        tools=ToolSettings(shell=ShellToolSettings(timeout=5, blocked_commands=[])),
    )

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))

    verify = runtime.tools.get("Verify")
    assert verify is not None
    assert runtime.agent.verification_status is verify.tracker


def test_build_runtime_applies_lightweight_tool_safety_settings(tmp_path: Path):
    settings = Settings(
        model=ModelSettings(
            base_url="https://api.test.com/v1",
            api_key="test-key",
            current_model="unknown-model",
        ),
        tools=ToolSettings(
            shell=ShellToolSettings(timeout=5, blocked_commands=[]),
            security_level="strict",
            allow_workspace_escape=True,
        ),
    )

    runtime = build_runtime(settings=settings, cwd=str(tmp_path))

    assert runtime.tools.get("Write").security_level == "strict"
    assert runtime.tools.get("Edit").security_level == "strict"
    assert runtime.tools.get("MultiEdit").security_level == "strict"
    assert runtime.tools.get("Read").allow_workspace_escape is True
    assert runtime.tools.get("Write").allow_workspace_escape is True
    assert runtime.tools.get("LS").allow_workspace_escape is True
    assert runtime.tools.get("Glob").allow_workspace_escape is True
    assert runtime.tools.get("Grep").allow_workspace_escape is True
