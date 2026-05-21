"""Structured repository map tool."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Optional

from codeflow.tools.base import BaseTool


class RepoMapTool(BaseTool):
    """Build a lightweight symbol map for Python code."""

    name = "RepoMap"
    read_only = True
    description = """Builds a structured symbol map for Python files, including classes, methods, functions, imports, and line numbers. Use for code localization before broad edits."""
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Absolute file or directory path inside the workspace. Defaults to workspace root.",
            },
            "query": {
                "type": "string",
                "description": "Optional case-insensitive filter for symbol names or file paths.",
            },
            "limit": {
                "type": "number",
                "description": "Maximum output entries. Defaults to 200.",
            },
        },
        "additionalProperties": False,
    }

    def __init__(self, workspace_root: Path | str):
        self.workspace_root = Path(workspace_root).resolve()

    async def execute(
        self,
        path: Optional[str] = None,
        query: Optional[str] = None,
        limit: int = 200,
    ) -> str:
        target = Path(path).resolve(strict=False) if path else self.workspace_root
        if not target.is_absolute():
            return f"Error: Path must be absolute: {path}"
        try:
            target.relative_to(self.workspace_root)
        except ValueError:
            return f"Error: Path is outside the workspace: {path}"

        files = [target] if target.is_file() else sorted(target.rglob("*.py"))
        query_lower = query.lower() if query else ""
        entries: list[str] = []
        for file_path in files:
            if any(part in {".git", "__pycache__", ".venv", "venv"} for part in file_path.parts):
                continue
            try:
                source = file_path.read_text(encoding="utf-8")
                tree = ast.parse(source)
            except (OSError, UnicodeDecodeError, SyntaxError):
                continue
            rel = str(file_path.relative_to(self.workspace_root))
            for item in _symbols_from_tree(tree, rel):
                if query_lower and query_lower not in item.lower():
                    continue
                entries.append(item)
                if len(entries) >= int(limit):
                    return "\n".join(entries)

        return "\n".join(entries) if entries else "No symbols found."


def _symbols_from_tree(tree: ast.AST, rel: str) -> list[str]:
    entries: list[str] = []
    for node in tree.body if isinstance(tree, ast.Module) else []:
        if isinstance(node, ast.ClassDef):
            entries.append(f"{rel}:{node.lineno} class {node.name}")
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    entries.append(f"{rel}:{child.lineno} method {node.name}.{child.name}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            entries.append(f"{rel}:{node.lineno} function {node.name}")
        elif isinstance(node, ast.Import):
            names = ", ".join(alias.name for alias in node.names)
            entries.append(f"{rel}:{node.lineno} import {names}")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names = ", ".join(alias.name for alias in node.names)
            entries.append(f"{rel}:{node.lineno} import_from {module} {names}")
    return entries
