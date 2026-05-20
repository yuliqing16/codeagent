from pathlib import Path
from unittest.mock import MagicMock

from codeflow.bootstrap import build_runtime
from codeflow.config.settings import (
    AgentSettings,
    ModelSettings,
    RetrySettings,
    Settings,
    ShellToolSettings,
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
        "EnterPlanMode",
        "ExitPlanMode",
        "Glob",
        "Grep",
        "LS",
        "Monitor",
        "Read",
        "Skill",
        "TodoWrite",
        "WebFetch",
        "WebSearch",
        "Write",
    }

    read_tool = runtime.tools.get("Read")
    write_tool = runtime.tools.get("Write")
    assert read_tool.read_tracker is write_tool.read_tracker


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
