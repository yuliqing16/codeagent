"""File operation tools"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Optional

from codeflow.tools.base import BaseTool


DEFAULT_READ_LIMIT = 2000
MAX_LINE_LENGTH = 2000
BINARY_SNIFF_BYTES = 8192
ProjectContextLoader = Callable[[Path], None]


def _looks_binary(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            chunk = fh.read(BINARY_SNIFF_BYTES)
    except OSError:
        return False
    if b"\x00" in chunk:
        return True
    return False


def _normalize_workspace_root(workspace_root: Optional[Path | str]) -> Optional[Path]:
    return Path(workspace_root).resolve() if workspace_root is not None else None


def _resolve_workspace_path(path_str: str, workspace_root: Optional[Path]) -> tuple[Optional[Path], Optional[str]]:
    path = Path(path_str)
    if not path.is_absolute():
        return None, f"Error: Path must be an absolute path: {path_str}"

    try:
        resolved = path.resolve(strict=False)
    except OSError as exc:
        return None, f"Error: Unable to resolve path {path_str}: {exc}"

    if workspace_root is not None:
        try:
            resolved.relative_to(workspace_root)
        except ValueError:
            return None, f"Error: Path is outside the workspace: {path_str}"

    return resolved, None


def _load_project_context(loader: Optional[ProjectContextLoader], path: Path) -> None:
    if loader is None:
        return
    try:
        loader(path)
    except Exception:
        return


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

    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        read_tracker: Optional[set[str]] = None,
        read_mtimes: Optional[dict[str, float]] = None,
        project_context_loader: Optional[ProjectContextLoader] = None,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.read_tracker = read_tracker if read_tracker is not None else set()
        # Tracks the mtime observed when the file was last read so that
        # downstream Write/Edit tools can detect external modifications
        # before overwriting user changes.
        self.read_mtimes = read_mtimes if read_mtimes is not None else {}
        self.project_context_loader = project_context_loader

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
        _load_project_context(self.project_context_loader, resolved_path)

        try:
            if not resolved_path.exists():
                return f"Error: File not found: {file_path}"
            if not resolved_path.is_file():
                return f"Error: Not a file: {file_path}"

            if _looks_binary(resolved_path):
                size = resolved_path.stat().st_size
                return (
                    f"Error: Cannot read binary file: {file_path} "
                    f"({size} bytes). Use the Bash tool with a dedicated viewer if needed."
                )

            try:
                content = resolved_path.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                return f"Error: File is not valid UTF-8 ({exc})"

            lines = content.splitlines()

            start_line = max(1, int(offset)) if offset is not None else 1
            if start_line > len(lines) + 1:
                selected_lines: list[tuple[int, str]] = []
            else:
                indexed_lines = list(enumerate(lines, start=1))
                selected_lines = indexed_lines[start_line - 1 :]

            effective_limit = (
                int(limit) if limit is not None else DEFAULT_READ_LIMIT
            )
            effective_limit = max(0, effective_limit)
            truncated_by_limit = len(selected_lines) > effective_limit
            selected_lines = selected_lines[:effective_limit]

            resolved_str = str(resolved_path.resolve())
            self.read_tracker.add(resolved_str)
            try:
                self.read_mtimes[resolved_str] = resolved_path.stat().st_mtime
            except OSError:
                # If we cannot stat now, drop any stale entry so that
                # downstream Write/Edit cannot rely on a phantom timestamp.
                self.read_mtimes.pop(resolved_str, None)

            result = []
            for line_number, line in selected_lines:
                if len(line) > MAX_LINE_LENGTH:
                    line = line[:MAX_LINE_LENGTH] + "... (truncated)"
                result.append(f"{line_number}: {line}")

            if truncated_by_limit:
                result.append(
                    f"... ({len(lines) - len(selected_lines) - (start_line - 1)} more lines, "
                    f"use offset/limit to read further)"
                )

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

    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        read_tracker: Optional[set[str]] = None,
        read_mtimes: Optional[dict[str, float]] = None,
        project_context_loader: Optional[ProjectContextLoader] = None,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.read_tracker = read_tracker if read_tracker is not None else set()
        self.read_mtimes = read_mtimes if read_mtimes is not None else {}
        self.project_context_loader = project_context_loader

    async def execute(self, file_path: str, content: str) -> str:
        resolved_path, error = _resolve_workspace_path(file_path, self.workspace_root)
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {file_path}"
        _load_project_context(self.project_context_loader, resolved_path)

        try:
            resolved_str = str(resolved_path.resolve())
            exists = resolved_path.exists()
            if exists and resolved_str not in self.read_tracker:
                return f"Error: Use the Read tool first before writing existing file: {file_path}"

            if exists and resolved_str in self.read_mtimes:
                try:
                    current_mtime = resolved_path.stat().st_mtime
                except OSError as exc:
                    return f"Error: Unable to stat file before write: {exc}"
                if current_mtime > self.read_mtimes[resolved_str] + 1e-6:
                    return (
                        f"Error: File was modified externally since last Read: {file_path}. "
                        "Re-read the file before writing."
                    )

            resolved_path.parent.mkdir(parents=True, exist_ok=True)
            resolved_path.write_text(content, encoding="utf-8")
            try:
                self.read_mtimes[resolved_str] = resolved_path.stat().st_mtime
            except OSError:
                self.read_mtimes.pop(resolved_str, None)
            self.read_tracker.add(resolved_str)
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

    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        project_context_loader: Optional[ProjectContextLoader] = None,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.project_context_loader = project_context_loader

    async def execute(self, path: str, ignore: Optional[list[str]] = None) -> str:
        resolved_path, error = _resolve_workspace_path(path, self.workspace_root)
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {path}"
        _load_project_context(self.project_context_loader, resolved_path)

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


class EditTool(BaseTool):
    """Replace a unique string in a file."""

    name = "Edit"
    description = """Performs an exact string replacement in a file.

Usage:
- The file_path parameter must be an absolute path inside the workspace.
- You MUST use the Read tool on the file before editing it.
- old_string must appear EXACTLY once in the file unless replace_all is true; otherwise the call fails so you can disambiguate.
- old_string and new_string must differ.
- This tool is preferred over Write for partial edits because it preserves unrelated content and is far cheaper in tokens."""

    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The absolute path to the file to edit",
            },
            "old_string": {
                "type": "string",
                "description": "Exact text to replace (must be unique unless replace_all is true)",
            },
            "new_string": {
                "type": "string",
                "description": "Replacement text",
            },
            "replace_all": {
                "type": "boolean",
                "description": "Replace every occurrence of old_string. Defaults to false.",
            },
        },
        "required": ["file_path", "old_string", "new_string"],
        "additionalProperties": False,
    }

    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        read_tracker: Optional[set[str]] = None,
        read_mtimes: Optional[dict[str, float]] = None,
        project_context_loader: Optional[ProjectContextLoader] = None,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.read_tracker = read_tracker if read_tracker is not None else set()
        self.read_mtimes = read_mtimes if read_mtimes is not None else {}
        self.project_context_loader = project_context_loader

    async def execute(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> str:
        resolved_path, error = _resolve_workspace_path(file_path, self.workspace_root)
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {file_path}"
        _load_project_context(self.project_context_loader, resolved_path)

        try:
            if not resolved_path.exists():
                return f"Error: File not found: {file_path}"
            if not resolved_path.is_file():
                return f"Error: Not a file: {file_path}"

            resolved_str = str(resolved_path.resolve())
            if resolved_str not in self.read_tracker:
                return f"Error: Use the Read tool first before editing: {file_path}"

            if old_string == new_string:
                return "Error: old_string and new_string must differ (no-op edit)"

            if resolved_str in self.read_mtimes:
                try:
                    current_mtime = resolved_path.stat().st_mtime
                except OSError as exc:
                    return f"Error: Unable to stat file before edit: {exc}"
                if current_mtime > self.read_mtimes[resolved_str] + 1e-6:
                    return (
                        f"Error: File was modified externally since last Read: {file_path}. "
                        "Re-read the file before editing."
                    )

            try:
                content = resolved_path.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                return f"Error: File is not valid UTF-8 ({exc})"

            occurrences = content.count(old_string)
            if occurrences == 0:
                return f"Error: old_string not found in {file_path}"
            if occurrences > 1 and not replace_all:
                return (
                    f"Error: old_string appears {occurrences} times in {file_path}; "
                    "provide a longer unique snippet or pass replace_all=true."
                )

            if replace_all:
                new_content = content.replace(old_string, new_string)
            else:
                new_content = content.replace(old_string, new_string, 1)

            resolved_path.write_text(new_content, encoding="utf-8")
            try:
                self.read_mtimes[resolved_str] = resolved_path.stat().st_mtime
            except OSError:
                self.read_mtimes.pop(resolved_str, None)
            replaced = occurrences if replace_all else 1
            return (
                f"Success: Edited {file_path} ({replaced} replacement"
                f"{'s' if replaced != 1 else ''})"
            )
        except Exception as exc:
            return f"Error editing file: {exc}"


class MultiEditTool(BaseTool):
    """Apply a sequence of Edit operations to a single file atomically."""

    name = "MultiEdit"
    description = """Applies multiple Edit operations to a single file in one call.

Usage:
- The file_path parameter must be an absolute path inside the workspace.
- You MUST use the Read tool on the file before editing it.
- edits is an ordered list of {old_string, new_string, replace_all?} objects.
- Each old_string is matched against the file content AS PRODUCED BY THE PREVIOUS EDIT, allowing chained refactors.
- If ANY edit fails, the file is left untouched and an error is returned (atomic semantics)."""

    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The absolute path to the file to edit",
            },
            "edits": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "old_string": {"type": "string"},
                        "new_string": {"type": "string"},
                        "replace_all": {"type": "boolean"},
                    },
                    "required": ["old_string", "new_string"],
                    "additionalProperties": False,
                },
                "minItems": 1,
                "description": "Ordered list of edits to apply",
            },
        },
        "required": ["file_path", "edits"],
        "additionalProperties": False,
    }

    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        read_tracker: Optional[set[str]] = None,
        read_mtimes: Optional[dict[str, float]] = None,
        project_context_loader: Optional[ProjectContextLoader] = None,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.read_tracker = read_tracker if read_tracker is not None else set()
        self.read_mtimes = read_mtimes if read_mtimes is not None else {}
        self.project_context_loader = project_context_loader

    async def execute(self, file_path: str, edits: list[dict]) -> str:
        resolved_path, error = _resolve_workspace_path(file_path, self.workspace_root)
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {file_path}"
        _load_project_context(self.project_context_loader, resolved_path)

        if not edits:
            return "Error: edits must be a non-empty list"

        try:
            if not resolved_path.exists():
                return f"Error: File not found: {file_path}"
            if not resolved_path.is_file():
                return f"Error: Not a file: {file_path}"

            resolved_str = str(resolved_path.resolve())
            if resolved_str not in self.read_tracker:
                return f"Error: Use the Read tool first before editing: {file_path}"

            if resolved_str in self.read_mtimes:
                try:
                    current_mtime = resolved_path.stat().st_mtime
                except OSError as exc:
                    return f"Error: Unable to stat file before edit: {exc}"
                if current_mtime > self.read_mtimes[resolved_str] + 1e-6:
                    return (
                        f"Error: File was modified externally since last Read: {file_path}. "
                        "Re-read the file before editing."
                    )

            try:
                original_content = resolved_path.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                return f"Error: File is not valid UTF-8 ({exc})"

            content = original_content
            applied = 0
            for index, edit in enumerate(edits, start=1):
                if not isinstance(edit, dict):
                    return f"Error: edits[{index}] is not an object"
                old_string = edit.get("old_string")
                new_string = edit.get("new_string")
                replace_all = bool(edit.get("replace_all", False))
                if old_string is None or new_string is None:
                    return f"Error: edits[{index}] missing old_string or new_string"
                if old_string == new_string:
                    return f"Error: edits[{index}] old_string and new_string must differ"

                occurrences = content.count(old_string)
                if occurrences == 0:
                    return f"Error: edits[{index}].old_string not found"
                if occurrences > 1 and not replace_all:
                    return (
                        f"Error: edits[{index}].old_string appears {occurrences} times; "
                        "provide a longer snippet or set replace_all=true"
                    )
                if replace_all:
                    content = content.replace(old_string, new_string)
                    applied += occurrences
                else:
                    content = content.replace(old_string, new_string, 1)
                    applied += 1

            if content == original_content:
                return "Error: edits resulted in no changes"

            resolved_path.write_text(content, encoding="utf-8")
            try:
                self.read_mtimes[resolved_str] = resolved_path.stat().st_mtime
            except OSError:
                self.read_mtimes.pop(resolved_str, None)
            return f"Success: Edited {file_path} ({applied} replacement{'s' if applied != 1 else ''} across {len(edits)} edit{'s' if len(edits) != 1 else ''})"
        except Exception as exc:
            return f"Error editing file: {exc}"
