"""File operation tools"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from codeflow.tools.base import BaseTool


def _default_workspace_root() -> Path:
    return Path(os.getcwd()).resolve()


def _resolve_workspace_path(path_str: str, workspace_root: Path) -> tuple[Optional[Path], Optional[str]]:
    path = Path(path_str)
    if not path.is_absolute():
        return None, f"Error: Path must be an absolute path: {path_str}"

    try:
        resolved = path.resolve(strict=False)
    except OSError as exc:
        return None, f"Error: Unable to resolve path {path_str}: {exc}"

    try:
        resolved.relative_to(workspace_root)
    except ValueError:
        return None, f"Error: Path is outside the workspace: {path_str}"

    return resolved, None


class ReadTool(BaseTool):
    """Reads a file from the local filesystem"""

    name = "Read"
    description = """Reads a file from the local filesystem.

Usage:
- The file_path parameter must be an absolute path inside the workspace
- By default, it reads up to 2000 lines starting from the beginning of the file
- You can optionally specify a 1-based line offset and limit for long files
- Any lines longer than 2000 characters will be truncated
- Results are returned as `<line>: <content>` with original line numbers preserved
- You have the capability to call multiple tools in a single response"""

    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The absolute path to the file to read"
            },
            "offset": {
                "type": "number",
                "description": "The 1-based line number to start reading from"
            },
            "limit": {
                "type": "number",
                "description": "The number of lines to read"
            }
        },
        "required": ["file_path"],
        "additionalProperties": False
    }

    def __init__(self, workspace_root: Optional[Path] = None, read_tracker: Optional[set[str]] = None):
        self.workspace_root = (workspace_root or _default_workspace_root()).resolve()
        self.read_tracker = read_tracker if read_tracker is not None else set()

    async def execute(
        self,
        file_path: str,
        offset: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> str:
        resolved_path, error = _resolve_workspace_path(file_path, self.workspace_root)
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {file_path}"

        try:
            if not resolved_path.exists():
                return f"Error: File not found: {file_path}"
            if not resolved_path.is_file():
                return f"Error: Not a file: {file_path}"

            content = resolved_path.read_text(encoding="utf-8")
            lines = content.splitlines()

            start_line = max(1, int(offset)) if offset is not None else 1
            if start_line > len(lines) + 1:
                selected_lines: list[tuple[int, str]] = []
            else:
                indexed_lines = list(enumerate(lines, start=1))
                selected_lines = indexed_lines[start_line - 1 :]

            if limit is not None:
                selected_lines = selected_lines[: max(0, int(limit))]

            self.read_tracker.add(str(resolved_path))

            result = []
            for line_number, line in selected_lines:
                if len(line) > 2000:
                    line = line[:2000] + "... (truncated)"
                result.append(f"{line_number}: {line}")

            return "\n".join(result)
        except Exception as exc:
            return f"Error reading file: {exc}"


FileReadTool = ReadTool


class WriteTool(BaseTool):
    """Writes a file to the local filesystem"""

    name = "Write"
    description = """Writes a file to the local filesystem.

Usage:
- The file_path parameter must be an absolute path inside the workspace.
- If this is an existing file, you MUST use the Read tool first to read the file's contents.
- ALWAYS prefer editing existing files in the codebase. NEVER write new files unless explicitly required.
- NEVER proactively create documentation files (*.md) or README files. Only create documentation files if explicitly requested by the User.
- Only use emojis if the user explicitly requests it."""

    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The absolute path to the file to write (must be absolute, not relative)"
            },
            "content": {
                "type": "string",
                "description": "The content to write to the file"
            }
        },
        "required": ["file_path", "content"],
        "additionalProperties": False
    }

    def __init__(self, workspace_root: Optional[Path] = None, read_tracker: Optional[set[str]] = None):
        self.workspace_root = (workspace_root or _default_workspace_root()).resolve()
        self.read_tracker = read_tracker if read_tracker is not None else set()

    async def execute(self, file_path: str, content: str) -> str:
        resolved_path, error = _resolve_workspace_path(file_path, self.workspace_root)
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {file_path}"

        try:
            if resolved_path.exists() and str(resolved_path) not in self.read_tracker:
                return f"Error: Use the Read tool first before writing existing file: {file_path}"

            resolved_path.parent.mkdir(parents=True, exist_ok=True)
            resolved_path.write_text(content, encoding="utf-8")
            return f"Success: Wrote {len(content)} characters to {resolved_path}"
        except Exception as exc:
            return f"Error writing file: {exc}"


FileWriteTool = WriteTool


class LSTool(BaseTool):
    """Lists files and directories in a given path"""

    name = "LS"
    description = """Lists files and directories in a given path. The path parameter must be an absolute path inside the workspace. You can optionally provide an array of glob patterns to ignore with the ignore parameter."""

    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The absolute path to the directory to list (must be absolute, not relative)"
            },
            "ignore": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of glob patterns to ignore"
            }
        },
        "required": ["path"],
        "additionalProperties": False
    }

    def __init__(self, workspace_root: Optional[Path] = None):
        self.workspace_root = (workspace_root or _default_workspace_root()).resolve()

    async def execute(self, path: str, ignore: Optional[list[str]] = None) -> str:
        resolved_path, error = _resolve_workspace_path(path, self.workspace_root)
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {path}"

        try:
            if not resolved_path.exists():
                return f"Error: Directory not found: {path}"
            if not resolved_path.is_dir():
                return f"Error: Not a directory: {path}"

            items = []
            for item in sorted(resolved_path.iterdir()):
                if ignore and any(item.match(pattern) for pattern in ignore):
                    continue
                suffix = "/" if item.is_dir() else ""
                items.append(f"{item.name}{suffix}")

            return "\n".join(items) if items else "(empty directory)"
        except Exception as exc:
            return f"Error listing directory: {exc}"


class FileListTool(BaseTool):
    """List directory contents (legacy)"""

    name = "list_directory"
    description = "List files and directories in a path"
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The absolute path to the directory to list"
            }
        },
        "required": ["path"]
    }

    def __init__(self, workspace_root: Optional[Path] = None):
        self.workspace_root = (workspace_root or _default_workspace_root()).resolve()

    async def execute(self, path: str) -> str:
        return await LSTool(workspace_root=self.workspace_root).execute(path=path)
