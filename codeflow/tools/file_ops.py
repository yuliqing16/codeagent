"""File operation tools"""

from __future__ import annotations

import os
import difflib
import re
from pathlib import Path
from typing import Callable, Optional

from codeflow.tools.base import BaseTool


DEFAULT_READ_LIMIT = 2000
MAX_LINE_LENGTH = 2000
BINARY_SNIFF_BYTES = 8192
ProjectContextLoader = Callable[[Path], None]


class BaselineTracker:
    """Tracks first-observed file contents for diff/revert. Instance-scoped."""

    def __init__(self) -> None:
        self._contents: dict[str, str | None] = {}

    def capture(self, path: Path) -> None:
        key = str(path.resolve())
        if key in self._contents:
            return
        try:
            if path.exists() and path.is_file() and not _looks_binary(path):
                self._contents[key] = path.read_text(encoding="utf-8")
            else:
                self._contents[key] = None
        except (OSError, UnicodeDecodeError):
            self._contents[key] = None

    def get(self, key: str) -> str | None:
        return self._contents.get(key)

    def has(self, key: str) -> bool:
        return key in self._contents

    def keys(self) -> list[str]:
        return list(self._contents.keys())

    def clear(self) -> None:
        self._contents.clear()


_DEFAULT_BASELINE = BaselineTracker()


def get_file_change_status(path: str | Path, baseline: BaselineTracker | None = None) -> str:
    """Return a simple change status relative to CodeFlow's baseline snapshot."""
    resolved = Path(path).resolve(strict=False)
    key = str(resolved)
    tracker = baseline or _DEFAULT_BASELINE
    if not tracker.has(key):
        return "untracked"
    baseline_content = tracker.get(key)
    if baseline_content is None:
        return "created" if resolved.exists() else "unchanged"
    if not resolved.exists():
        return "deleted"
    try:
        current = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "unknown"
    return "changed" if current != baseline_content else "unchanged"


def _short_workspace_path(path: Path, workspace_root: Optional[Path]) -> str:
    if workspace_root is None:
        return path.name
    try:
        return str(path.resolve().relative_to(workspace_root))
    except ValueError:
        return path.name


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


def _resolve_workspace_path(
    path_str: str,
    workspace_root: Optional[Path],
    allow_workspace_escape: bool = False,
    restrict_write_outside_workspace: bool = False,
    allowed_extra_paths: Optional[list[Path]] = None,
) -> tuple[Optional[Path], Optional[str]]:
    path = Path(path_str)
    if not path.is_absolute():
        base = workspace_root or Path.cwd().resolve()
        path = base / path

    try:
        resolved = path.resolve(strict=False)
    except OSError as exc:
        return None, f"Error: Unable to resolve path {path_str}: {exc}"

    # Legacy allow_workspace_escape flag (kept for backward compat).
    # When True, all path restrictions are bypassed.
    if allow_workspace_escape:
        return resolved, None

    # When restrict_write_outside_workspace is True, block writes to paths
    # outside the workspace (unless the path is in allowed_extra_paths).
    # This is the new default for write tools.
    if restrict_write_outside_workspace and workspace_root is not None:
        inside = False
        try:
            resolved.relative_to(workspace_root)
            inside = True
        except ValueError:
            pass
        if not inside and allowed_extra_paths:
            for extra in allowed_extra_paths:
                try:
                    resolved.relative_to(extra)
                    inside = True
                    break
                except ValueError:
                    pass
        if not inside:
            return None, f"Error: Cannot write to path outside the workspace: {path_str}"

    # For read operations (restrict_write_outside_workspace=False),
    # we no longer block paths outside the workspace.
    # For write operations, the check above already handled it.
    return resolved, None


def _is_strict_security(security_level: str) -> bool:
    return security_level.lower() == "strict"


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
    read_only = True
    description = """Reads a file from the local filesystem.

Usage:
- The file_path parameter may be absolute or relative to the workspace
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
                "description": "The path to the file to read, absolute or relative to the workspace"
            },
            "offset": {
                "type": "integer",
                "description": "The 1-based line number to start reading from"
            },
            "limit": {
                "type": "integer",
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
        baseline: Optional[BaselineTracker] = None,
        allow_workspace_escape: bool = False,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.read_tracker = read_tracker if read_tracker is not None else set()
        self.read_mtimes = read_mtimes if read_mtimes is not None else {}
        self.project_context_loader = project_context_loader
        self.baseline = baseline or _DEFAULT_BASELINE
        self.allow_workspace_escape = allow_workspace_escape

    async def execute(
        self,
        file_path: str,
        offset: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> str:
        resolved_path, error = _resolve_workspace_path(
            file_path,
            self.workspace_root,
            allow_workspace_escape=self.allow_workspace_escape,
        )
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
            self.baseline.capture(resolved_path)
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
    mutates_files = True
    description = """Writes a file to the local filesystem.

Usage:
- The file_path parameter may be absolute or relative to the workspace.
- In simple security mode, existing files can be overwritten directly. In strict mode, use Read first before overwriting existing files.
- ALWAYS prefer editing existing files in the codebase. NEVER write new files unless explicitly required.
- NEVER proactively create documentation files (*.md) or README files. Only create documentation files if explicitly requested by the User.
- Only use emojis if the user explicitly requests it."""

    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The path to the file to write, absolute or relative to the workspace"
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
        baseline: Optional[BaselineTracker] = None,
        security_level: str = "simple",
        allow_workspace_escape: bool = False,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.read_tracker = read_tracker if read_tracker is not None else set()
        self.read_mtimes = read_mtimes if read_mtimes is not None else {}
        self.project_context_loader = project_context_loader
        self.baseline = baseline or _DEFAULT_BASELINE
        self.security_level = security_level
        self.allow_workspace_escape = allow_workspace_escape
        # Extra paths allowed for writes outside workspace (e.g. skill dirs).
        self.allowed_extra_paths: list[Path] = []

    async def execute(self, file_path: str, content: str) -> str:
        resolved_path, error = _resolve_workspace_path(
            file_path,
            self.workspace_root,
            allow_workspace_escape=self.allow_workspace_escape,
            restrict_write_outside_workspace=True,
            allowed_extra_paths=self.allowed_extra_paths,
        )
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {file_path}"
        _load_project_context(self.project_context_loader, resolved_path)

        try:
            resolved_str = str(resolved_path.resolve())
            exists = resolved_path.exists()
            self.baseline.capture(resolved_path)
            strict_security = _is_strict_security(self.security_level)
            if strict_security and exists and resolved_str not in self.read_tracker:
                return f"Error: Use the Read tool first before writing existing file: {file_path}"

            if strict_security and exists and resolved_str in self.read_mtimes:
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
    read_only = True
    description = """Lists files and directories in a given path. The path parameter may be absolute or relative to the workspace. You can optionally provide an array of glob patterns to ignore with the ignore parameter."""

    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The path to the directory to list, absolute or relative to the workspace"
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
        allow_workspace_escape: bool = False,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.project_context_loader = project_context_loader
        self.allow_workspace_escape = allow_workspace_escape

    async def execute(self, path: str, ignore: Optional[list[str]] = None) -> str:
        resolved_path, error = _resolve_workspace_path(
            path,
            self.workspace_root,
            allow_workspace_escape=self.allow_workspace_escape,
        )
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
    mutates_files = True
    description = """Performs an exact string replacement in a file.

Usage:
- The file_path parameter may be absolute or relative to the workspace.
- In strict security mode, use Read before editing existing files.
- old_string must appear EXACTLY once in the file unless replace_all is true; otherwise the call fails so you can disambiguate.
- old_string and new_string must differ.
- This tool is preferred over Write for partial edits because it preserves unrelated content and is far cheaper in tokens."""

    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The path to the file to edit, absolute or relative to the workspace",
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
        baseline: Optional[BaselineTracker] = None,
        security_level: str = "simple",
        allow_workspace_escape: bool = False,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.read_tracker = read_tracker if read_tracker is not None else set()
        self.read_mtimes = read_mtimes if read_mtimes is not None else {}
        self.project_context_loader = project_context_loader
        self.baseline = baseline or _DEFAULT_BASELINE
        self.security_level = security_level
        self.allow_workspace_escape = allow_workspace_escape
        # Extra paths allowed for writes outside workspace (e.g. skill dirs).
        self.allowed_extra_paths: list[Path] = []

    async def execute(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> str:
        resolved_path, error = _resolve_workspace_path(
            file_path,
            self.workspace_root,
            allow_workspace_escape=self.allow_workspace_escape,
            restrict_write_outside_workspace=True,
            allowed_extra_paths=self.allowed_extra_paths,
        )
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
            self.baseline.capture(resolved_path)
            strict_security = _is_strict_security(self.security_level)
            if strict_security and resolved_str not in self.read_tracker:
                return f"Error: Use the Read tool first before editing: {file_path}"

            if old_string == new_string:
                return "Error: old_string and new_string must differ (no-op edit)"

            if strict_security and resolved_str in self.read_mtimes:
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
    mutates_files = True
    description = """Applies multiple Edit operations to a single file in one call.

Usage:
- The file_path parameter may be absolute or relative to the workspace.
- In strict security mode, use Read before editing existing files.
- edits is an ordered list of {old_string, new_string, replace_all?} objects.
- Each old_string is matched against the file content AS PRODUCED BY THE PREVIOUS EDIT, allowing chained refactors.
- If ANY edit fails, the file is left untouched and an error is returned (atomic semantics)."""

    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The path to the file to edit, absolute or relative to the workspace",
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
        baseline: Optional[BaselineTracker] = None,
        security_level: str = "simple",
        allow_workspace_escape: bool = False,
    ):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.read_tracker = read_tracker if read_tracker is not None else set()
        self.read_mtimes = read_mtimes if read_mtimes is not None else {}
        self.project_context_loader = project_context_loader
        self.baseline = baseline or _DEFAULT_BASELINE
        self.security_level = security_level
        self.allow_workspace_escape = allow_workspace_escape
        # Extra paths allowed for writes outside workspace (e.g. skill dirs).
        self.allowed_extra_paths: list[Path] = []

    async def execute(self, file_path: str, edits: list[dict]) -> str:
        resolved_path, error = _resolve_workspace_path(
            file_path,
            self.workspace_root,
            allow_workspace_escape=self.allow_workspace_escape,
            restrict_write_outside_workspace=True,
            allowed_extra_paths=self.allowed_extra_paths,
        )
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
            self.baseline.capture(resolved_path)
            strict_security = _is_strict_security(self.security_level)
            if strict_security and resolved_str not in self.read_tracker:
                return f"Error: Use the Read tool first before editing: {file_path}"

            if strict_security and resolved_str in self.read_mtimes:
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


class DiffTool(BaseTool):
    """Show changes made to a file since CodeFlow first observed it."""

    name = "Diff"
    read_only = True
    description = """Shows a unified diff for a file relative to the snapshot captured when CodeFlow first read or edited it. Use this before final responses or before reverting changes."""
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path to a file inside the workspace. If omitted, all tracked changed files are shown.",
            }
        },
        "additionalProperties": False,
    }

    def __init__(self, workspace_root: Optional[Path | str] = None, baseline: Optional[BaselineTracker] = None):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.baseline = baseline or _DEFAULT_BASELINE

    async def execute(self, file_path: Optional[str] = None) -> str:
        paths: list[Path] = []
        if file_path:
            resolved_path, error = _resolve_workspace_path(file_path, self.workspace_root)
            if error:
                return error
            if resolved_path is None:
                return f"Error: Invalid path: {file_path}"
            paths = [resolved_path]
        else:
            for key in self.baseline.keys():
                path = Path(key)
                if self.workspace_root is not None:
                    try:
                        path.relative_to(self.workspace_root)
                    except ValueError:
                        continue
                paths.append(path)

        chunks: list[str] = []
        for path in paths:
            key = str(path.resolve())
            if not self.baseline.has(key):
                self.baseline.capture(path)
            baseline_content = self.baseline.get(key)
            current = None
            try:
                if path.exists() and path.is_file():
                    current = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                chunks.append(f"Error reading {path}: {exc}")
                continue

            if baseline_content == current:
                continue
            rel = _short_workspace_path(path, self.workspace_root)
            before = [] if baseline_content is None else baseline_content.splitlines(keepends=True)
            after = [] if current is None else current.splitlines(keepends=True)
            chunks.extend(
                difflib.unified_diff(
                    before,
                    after,
                    fromfile=f"baseline/{rel}",
                    tofile=f"current/{rel}",
                    lineterm="",
                )
            )

        return "\n".join(chunks) if chunks else "No changes tracked."


class RevertTool(BaseTool):
    """Restore a file to CodeFlow's first-observed snapshot."""

    name = "RevertOwnChanges"
    mutates_files = True
    description = """Reverts a file to the snapshot captured when CodeFlow first read or edited it. Use only for changes made during this session."""
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path to the file to restore",
            }
        },
        "required": ["file_path"],
        "additionalProperties": False,
    }

    def __init__(self, workspace_root: Optional[Path | str] = None, baseline: Optional[BaselineTracker] = None):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.baseline = baseline or _DEFAULT_BASELINE
        # Extra paths allowed for writes outside workspace (e.g. skill dirs).
        self.allowed_extra_paths: list[Path] = []

    async def execute(self, file_path: str) -> str:
        resolved_path, error = _resolve_workspace_path(
            file_path,
            self.workspace_root,
            restrict_write_outside_workspace=True,
            allowed_extra_paths=self.allowed_extra_paths,
        )
        if error:
            return error
        if resolved_path is None:
            return f"Error: Invalid path: {file_path}"
        key = str(resolved_path.resolve())
        if not self.baseline.has(key):
            return f"Error: No CodeFlow snapshot recorded for {file_path}"
        baseline_content = self.baseline.get(key)
        try:
            if baseline_content is None:
                if resolved_path.exists():
                    resolved_path.unlink()
                return f"Reverted {resolved_path} by deleting file created during this session"
            resolved_path.parent.mkdir(parents=True, exist_ok=True)
            resolved_path.write_text(baseline_content, encoding="utf-8")
            return f"Reverted {resolved_path}"
        except OSError as exc:
            return f"Error reverting file: {exc}"


class PatchApplyTool(BaseTool):
    """Apply a simple unified diff patch."""

    name = "PatchApply"
    mutates_files = True
    description = """Applies a unified diff patch to files inside the workspace. Prefer Edit/MultiEdit for small changes and PatchApply for generated diffs that should be applied atomically."""
    parameters = {
        "type": "object",
        "properties": {
            "patch": {
                "type": "string",
                "description": "Unified diff content",
            }
        },
        "required": ["patch"],
        "additionalProperties": False,
    }

    def __init__(self, workspace_root: Optional[Path | str] = None, baseline: Optional[BaselineTracker] = None):
        self.workspace_root = _normalize_workspace_root(workspace_root)
        self.baseline = baseline or _DEFAULT_BASELINE
        # Extra paths allowed for writes outside workspace (e.g. skill dirs).
        self.allowed_extra_paths: list[Path] = []

    async def execute(self, patch: str) -> str:
        try:
            file_patches = _parse_unified_patch(patch)
            if not file_patches:
                return "Error: No file hunks found in patch"
            updated: dict[Path, str] = {}
            for relative_path, hunks in file_patches:
                if self.workspace_root is None:
                    return "Error: workspace_root is required for PatchApply"
                path = (self.workspace_root / relative_path).resolve(strict=False)
                # Write restriction: only allow workspace paths + extra paths
                write_ok = False
                try:
                    path.relative_to(self.workspace_root)
                    write_ok = True
                except ValueError:
                    pass
                if not write_ok:
                    for extra in self.allowed_extra_paths:
                        try:
                            path.relative_to(extra)
                            write_ok = True
                            break
                        except ValueError:
                            pass
                if not write_ok:
                    return f"Error: Cannot write to path outside the workspace: {relative_path}"
                self.baseline.capture(path)
                original = path.read_text(encoding="utf-8") if path.exists() else ""
                updated[path] = _apply_hunks(original, hunks)
            for path, content in updated.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            return f"Applied patch to {len(updated)} file{'s' if len(updated) != 1 else ''}"
        except Exception as exc:
            return f"Error applying patch: {exc}"


def _clean_patch_path(raw: str) -> str:
    path = raw.strip().split("\t", 1)[0]
    if path.startswith("a/") or path.startswith("b/"):
        path = path[2:]
    return path


def _parse_unified_patch(patch: str) -> list[tuple[str, list[list[str]]]]:
    lines = patch.splitlines()
    result: list[tuple[str, list[list[str]]]] = []
    index = 0
    while index < len(lines):
        if not lines[index].startswith("--- "):
            index += 1
            continue
        index += 1
        if index >= len(lines) or not lines[index].startswith("+++ "):
            raise ValueError("Malformed patch: missing +++ file header")
        relative_path = _clean_patch_path(lines[index][4:])
        index += 1
        hunks: list[list[str]] = []
        while index < len(lines) and not lines[index].startswith("--- "):
            if lines[index].startswith("@@ "):
                hunk = [lines[index]]
                index += 1
                while index < len(lines) and not lines[index].startswith("@@ ") and not lines[index].startswith("--- "):
                    hunk.append(lines[index])
                    index += 1
                hunks.append(hunk)
            else:
                index += 1
        result.append((relative_path, hunks))
    return result


def _apply_hunks(original: str, hunks: list[list[str]]) -> str:
    lines = original.splitlines()
    output: list[str] = []
    source_index = 0
    hunk_re = re.compile(r"@@ -(?P<old_start>\d+)(?:,\d+)? \+(?P<new_start>\d+)(?:,\d+)? @@")
    for hunk in hunks:
        match = hunk_re.match(hunk[0])
        if not match:
            raise ValueError(f"Malformed hunk header: {hunk[0]}")
        old_start = int(match.group("old_start")) - 1
        if old_start < source_index:
            raise ValueError("Overlapping hunks are not supported")
        output.extend(lines[source_index:old_start])
        source_index = old_start
        for raw in hunk[1:]:
            if not raw:
                raise ValueError("Malformed empty patch line")
            marker = raw[0]
            value = raw[1:]
            if marker == " ":
                if source_index >= len(lines) or lines[source_index] != value:
                    raise ValueError(f"Patch context mismatch: {value}")
                output.append(lines[source_index])
                source_index += 1
            elif marker == "-":
                if source_index >= len(lines) or lines[source_index] != value:
                    raise ValueError(f"Patch removal mismatch: {value}")
                source_index += 1
            elif marker == "+":
                output.append(value)
            elif raw == r"\ No newline at end of file":
                continue
            else:
                raise ValueError(f"Unknown patch marker: {marker}")
    output.extend(lines[source_index:])
    return "\n".join(output) + ("\n" if original.endswith("\n") or output else "")
