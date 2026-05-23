"""Helpers for loading project-level context files."""

from __future__ import annotations

from pathlib import Path

from codeflow.config.paths import get_global_config_dir


PROJECT_CONTEXT_FILENAMES = ("AGENTS.md", "CLAUDE.md")
SYSTEM_PROMPT_FILENAME = "SYSTEM.md"
APPEND_SYSTEM_PROMPT_FILENAME = "APPEND_SYSTEM.md"


def _nearest_project_root(start: Path) -> Path:
    current = start.resolve(strict=False)
    if current.is_file():
        current = current.parent

    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return current


def _doc_name(root: Path, agents_path: Path) -> str:
    try:
        return str(agents_path.relative_to(root))
    except ValueError:
        return str(agents_path)


def _candidate_dirs(root: Path, leaf: Path) -> list[Path]:
    try:
        relative = leaf.resolve(strict=False).relative_to(root)
    except ValueError:
        return [root]

    dirs = [root]
    current = root
    for part in relative.parts:
        current = current / part
        dirs.append(current)
    return dirs


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return None


def _config_dir(root: Path) -> Path:
    return root / ".codeflow"


def load_system_prompt_files(context_manager, root: str | Path) -> None:
    """Load optional SYSTEM.md and APPEND_SYSTEM.md prompt customizations.

    Global files live under ~/.codeflow. Project files live under
    <project>/.codeflow and override or append after global files.
    """
    project_root = Path(root).resolve(strict=False)
    config_dirs = [get_global_config_dir(), _config_dir(project_root)]

    replacement: str | None = None
    append_parts: list[str] = []
    for config_dir in config_dirs:
        system_content = _read_text(config_dir / SYSTEM_PROMPT_FILENAME)
        if system_content is not None:
            replacement = system_content.strip()

        append_content = _read_text(config_dir / APPEND_SYSTEM_PROMPT_FILENAME)
        if append_content is not None and append_content.strip():
            append_parts.append(append_content.strip())

    if replacement is not None:
        prompt = replacement
    else:
        prompt = context_manager.system_layer.prompt

    if append_parts:
        prompt = "\n\n".join(part for part in [prompt, *append_parts] if part)

    if replacement is not None or append_parts:
        context_manager.system_layer.set_prompt(prompt)


def load_project_docs_for_path(
    context_manager,
    path: str | Path,
    workspace_root: str | Path | None = None,
) -> None:
    """Load AGENTS.md and CLAUDE.md files that apply to a filesystem path.

    Broader files are loaded first and deeper files later, so later project
    docs can override more general rules when both apply.
    """
    raw_path = Path(path)
    root = (
        _nearest_project_root(Path(workspace_root))
        if workspace_root is not None
        else _nearest_project_root(raw_path)
    )
    leaf = raw_path if raw_path.is_dir() else raw_path.parent

    for directory in _candidate_dirs(root, leaf):
        for filename in PROJECT_CONTEXT_FILENAMES:
            doc_path = directory / filename
            if not doc_path.exists() or not doc_path.is_file():
                continue
            content = _read_text(doc_path)
            if content is None:
                continue
            context_manager.add_project_doc(_doc_name(root, doc_path), content)


def load_project_docs_into_context(context_manager, cwd: str | None = None) -> None:
    """Load stable project docs and optional prompt customizations."""
    path = Path(cwd or Path.cwd())
    root = _nearest_project_root(path)
    load_system_prompt_files(context_manager, root)
    load_project_docs_for_path(context_manager, path, workspace_root=root)
