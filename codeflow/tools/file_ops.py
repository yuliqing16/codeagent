"""File operation tools"""

from __future__ import annotations

import os
import difflib
import re
from pathlib import Path
from typing import Callable, Optional

from codeflow.tools.base import BaseTool
from codeflow.utils.truncation import (
    DEFAULT_READ_TOKEN_BUDGET,
    MAX_READ_TOKEN_BUDGET,
    select_lines_with_token_budget,
    format_truncation_marker,
)


# Legacy constant kept for backward compatibility with tests / imports.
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


def get_file_change_status(path: str | Path, baseline: BaselineTracker | None = None) -> str:
    """Return a simple change status relative to CodeFlow's baseline snapshot."""
    if baseline is None:
        return "untracked"
    resolved = Path(path).resolve(strict=False)
    key = str(resolved)
    if not baseline.has(key):
        return "untracked"
    baseline_content = baseline.get(key)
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
- By default, the output is limited by a TOKEN BUDGET (not a fixed line count)
  so large files are automatically truncated in the middle, preserving the
  head (imports, definitions) and tail (closing functions, exports).
- If the file exceeds the budget, a truncation marker shows the skipped range.
- Use offset/limit to read a specific contiguous region (no middle truncation).
- Any lines longer than 2000 characters will be truncated
- Results are returned as `<line>: <content>` with original line numbers preserved
- The output includes a metadata header with file path, total lines, and token info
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
                "description": "The 1-based line number to start reading from (disables middle truncation)"
            },
            "limit": {
                "type": "integer",
                "description": "The number of lines to read (disables middle truncation)"
            },
            "token_budget": {
                "type": "integer",
                "description": (
                    "Maximum tokens the output may consume. "
                    f"Default {DEFAULT_READ_TOKEN_BUDGET}, max {MAX_READ_TOKEN_BUDGET}. "
                    "Only specify if you need more or less context."
                )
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
        self.baseline = baseline if baseline is not None else BaselineTracker()
        self.allow_workspace_escape = allow_workspace_escape

    async def execute(
        self,
        file_path: str,
        offset: Optional[int] = None,
        limit: Optional[int] = None,
        token_budget: Optional[int] = None,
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
            indexed_lines = list(enumerate(lines, start=1))

            # Resolve token budget
            effective_budget = DEFAULT_READ_TOKEN_BUDGET
            if token_budget is not None:
                effective_budget = max(1, min(int(token_budget), MAX_READ_TOKEN_BUDGET))

            # Use the new token-budget-based selection
            truncation = select_lines_with_token_budget(
                indexed_lines,
                token_budget=effective_budget,
                offset=offset,
                limit=limit,
            )

            resolved_str = str(resolved_path.resolve())
            self.baseline.capture(resolved_path)
            self.read_tracker.add(resolved_str)
            try:
                self.read_mtimes[resolved_str] = resolved_path.stat().st_mtime
            except OSError:
                self.read_mtimes.pop(resolved_str, None)

            # Build metadata header
            rel_path = _short_workspace_path(resolved_path, self.workspace_root)
            header_parts = [f"File: {rel_path}"]
            header_parts.append(f"Lines: {truncation.total_lines}")
            if truncation.total_tokens > 0:
                header_parts.append(f"Tokens: ~{truncation.total_tokens:,}")
            if truncation.truncated:
                header_parts.append("[truncated]")

            result = [f"# {' | '.join(header_parts)}"]

            # Render head lines
            for line_number, line in truncation.lines[:truncation.head_line_count]:
                if len(line) > MAX_LINE_LENGTH:
                    line = line[:MAX_LINE_LENGTH] + "... (truncated)"
                result.append(f"{line_number}: {line}")

            # Insert truncation marker if needed
            if truncation.truncated and truncation.skipped_line_start > 0:
                marker = format_truncation_marker(
                    truncation.skipped_line_start,
                    truncation.skipped_line_end,
                    truncation.total_tokens,
                )
                result.append(marker)

                # Render tail lines
                for line_number, line in truncation.lines[truncation.head_line_count:]:
                    if len(line) > MAX_LINE_LENGTH:
                        line = line[:MAX_LINE_LENGTH] + "... (truncated)"
                    result.append(f"{line_number}: {line}")

            return "\n".join(result)
        except Exception as exc:
            return f"Error reading file: {exc}"


FileReadTool = ReadTool


class ReadBatchTool(BaseTool):
    """Reads multiple files in a single call with shared token budget."""

    name = "ReadBatch"
    read_only = True
    description = """Reads multiple files from the local filesystem in a single call.

Usage:
- Provide a list of file paths (absolute or relative to workspace)
- All files share a combined token budget; files that fit are shown in full,
  and those that exceed their per-file share are middle-truncated
- Each file output is separated by a header line
- Use this when you need to read several related files at once (e.g. a module + its test)
- For a single file, prefer the Read tool"""

    parameters = {
        "type": "object",
        "properties": {
            "file_paths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of file paths to read, absolute or relative to the workspace",
            },
            "token_budget": {
                "type": "integer",
                "description": (
                    "Combined token budget for all files. "
                    f"Default {DEFAULT_READ_TOKEN_BUDGET}, max {MAX_READ_TOKEN_BUDGET}. "
                    "Budget is distributed equally across files."
                ),
            },
        },
        "required": ["file_paths"],
        "additionalProperties": False,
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
        self.baseline = baseline if baseline is not None else BaselineTracker()
        self.allow_workspace_escape = allow_workspace_escape

    async def execute(
        self,
        file_paths: list[str],
        token_budget: Optional[int] = None,
    ) -> str:
        if not file_paths:
            return "Error: file_paths must be a non-empty list"

        effective_budget = DEFAULT_READ_TOKEN_BUDGET
        if token_budget is not None:
            effective_budget = max(1, min(int(token_budget), MAX_READ_TOKEN_BUDGET))

        per_file_budget = max(100, effective_budget // len(file_paths))

        # Reuse a single ReadTool instance for consistent tracking.
        read_tool = ReadTool(
            workspace_root=self.workspace_root,
            read_tracker=self.read_tracker,
            read_mtimes=self.read_mtimes,
            project_context_loader=self.project_context_loader,
            baseline=self.baseline,
            allow_workspace_escape=self.allow_workspace_escape,
        )

        results: list[str] = []
        for fp in file_paths:
            result = await read_tool.execute(
                file_path=fp,
                token_budget=per_file_budget,
            )
            results.append(result)

        # Sync back tracker state from the shared read_tool.
        self.read_tracker.update(read_tool.read_tracker)
        self.read_mtimes.update(read_tool.read_mtimes)

        return "\n\n---\n\n".join(results)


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
        self.baseline = baseline if baseline is not None else BaselineTracker()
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
        self.baseline = baseline if baseline is not None else BaselineTracker()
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
        self.baseline = baseline if baseline is not None else BaselineTracker()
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
        self.baseline = baseline if baseline is not None else BaselineTracker()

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
        self.baseline = baseline if baseline is not None else BaselineTracker()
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
        self.baseline = baseline if baseline is not None else BaselineTracker()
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
    trailing_newline = original.endswith("\n")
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
        last_output_marker: str | None = None
        for raw in hunk[1:]:
            if not raw:
                raise ValueError("Malformed empty patch line")
            if raw == r"\ No newline at end of file":
                if last_output_marker in {" ", "+"}:
                    trailing_newline = False
                continue
            marker = raw[0]
            value = raw[1:]
            if marker == " ":
                if source_index >= len(lines) or lines[source_index] != value:
                    raise ValueError(f"Patch context mismatch: {value}")
                output.append(lines[source_index])
                source_index += 1
                trailing_newline = True
                last_output_marker = marker
            elif marker == "-":
                if source_index >= len(lines) or lines[source_index] != value:
                    raise ValueError(f"Patch removal mismatch: {value}")
                source_index += 1
                last_output_marker = marker
            elif marker == "+":
                output.append(value)
                trailing_newline = True
                last_output_marker = marker
            else:
                raise ValueError(f"Unknown patch marker: {marker}")
    tail = lines[source_index:]
    output.extend(tail)
    if tail:
        trailing_newline = original.endswith("\n")
    return "\n".join(output) + ("\n" if output and trailing_newline else "")
