from pathlib import Path

from codeflow.agent.context import ContextManager
from codeflow.project_context import (
    load_project_docs_for_path,
    load_project_docs_into_context,
)


def test_load_project_docs_from_repo_root_to_cwd(tmp_path: Path):
    repo = tmp_path / "repo"
    nested = repo / "packages" / "app"
    nested.mkdir(parents=True)
    (repo / ".git").mkdir()
    (repo / "AGENTS.md").write_text("root rules", encoding="utf-8")
    (repo / "CLAUDE.md").write_text("root claude rules", encoding="utf-8")
    (repo / "packages" / "AGENTS.md").write_text("package rules", encoding="utf-8")
    (nested / "AGENTS.md").write_text("app rules", encoding="utf-8")
    (nested / "CLAUDE.md").write_text("app claude rules", encoding="utf-8")

    context = ContextManager()
    load_project_docs_into_context(context, cwd=str(nested))

    assert list(context.project_docs_layer.docs) == [
        "AGENTS.md",
        "CLAUDE.md",
        "packages/AGENTS.md",
        "packages/app/AGENTS.md",
        "packages/app/CLAUDE.md",
    ]
    assert context.project_docs_layer.get_doc("AGENTS.md") == "root rules"
    assert context.project_docs_layer.get_doc("CLAUDE.md") == "root claude rules"
    assert context.project_docs_layer.get_doc("packages/AGENTS.md") == "package rules"
    assert context.project_docs_layer.get_doc("packages/app/AGENTS.md") == "app rules"
    assert context.project_docs_layer.get_doc("packages/app/CLAUDE.md") == "app claude rules"


def test_load_project_docs_for_file_path_loads_deeper_agents(tmp_path: Path):
    repo = tmp_path / "repo"
    nested = repo / "src" / "feature"
    nested.mkdir(parents=True)
    (repo / ".git").mkdir()
    (repo / "AGENTS.md").write_text("root rules", encoding="utf-8")
    (nested / "AGENTS.md").write_text("feature rules", encoding="utf-8")
    target = nested / "module.py"
    target.write_text("print('x')\n", encoding="utf-8")

    context = ContextManager()
    load_project_docs_for_path(context, target, workspace_root=repo)

    assert list(context.project_docs_layer.docs) == [
        "AGENTS.md",
        "src/feature/AGENTS.md",
    ]
    assert context.project_docs_layer.get_doc("src/feature/AGENTS.md") == "feature rules"


def test_load_system_prompt_override_and_append(tmp_path: Path):
    config_dir = tmp_path / ".codeflow"
    config_dir.mkdir()
    (config_dir / "SYSTEM.md").write_text("Custom system prompt", encoding="utf-8")
    (config_dir / "APPEND_SYSTEM.md").write_text("Extra system rules", encoding="utf-8")

    context = ContextManager()
    load_project_docs_into_context(context, cwd=str(tmp_path))

    assert context.system_layer.prompt == "Custom system prompt\n\nExtra system rules"
