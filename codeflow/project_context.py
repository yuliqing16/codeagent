"""Helpers for loading project-level context files."""

from __future__ import annotations

from pathlib import Path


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


def load_project_docs_for_path(
    context_manager,
    path: str | Path,
    workspace_root: str | Path | None = None,
) -> None:
    """Load AGENTS.md files that apply to a filesystem path.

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
        agents_path = directory / "AGENTS.md"
        if not agents_path.exists() or not agents_path.is_file():
            continue
        try:
            context_manager.add_project_doc(
                _doc_name(root, agents_path),
                agents_path.read_text(encoding="utf-8"),
            )
        except Exception:
            continue


def load_project_docs_into_context(context_manager, cwd: str | None = None) -> None:
    """Load stable project documents such as AGENTS.md into a context manager."""
    load_project_docs_for_path(context_manager, Path(cwd or Path.cwd()))
