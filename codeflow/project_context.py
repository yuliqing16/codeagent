"""Helpers for loading project-level context files."""

from __future__ import annotations

from pathlib import Path


def load_project_docs_into_context(context_manager, cwd: str | None = None) -> None:
    """Load stable project documents such as AGENTS.md into a context manager."""
    root = Path(cwd or Path.cwd())
    agents_path = root / "AGENTS.md"
    if not agents_path.exists():
        return

    try:
        context_manager.add_project_doc("AGENTS.md", agents_path.read_text(encoding="utf-8"))
    except Exception:
        return
