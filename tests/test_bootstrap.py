from pathlib import Path
from unittest.mock import MagicMock

from codeflow.bootstrap import build_runtime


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
        "Bash",
        "Glob",
        "Grep",
        "LS",
        "Read",
        "Skill",
        "TodoWrite",
        "WebFetch",
        "WebSearch",
        "Write",
        "activate_skill",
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
