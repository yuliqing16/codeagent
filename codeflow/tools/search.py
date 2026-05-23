"""Search tools for file pattern matching and content search"""

from __future__ import annotations

import glob
import os
import re
from pathlib import Path
from typing import Callable, Optional

from codeflow.tools.base import BaseTool

ProjectContextLoader = Callable[[Path], None]


def _default_workspace_root() -> Path:
    return Path(os.getcwd()).resolve()


def _resolve_search_path(
    path: Optional[str],
    workspace_root: Path,
    allow_workspace_escape: bool = False,
) -> tuple[Optional[Path], Optional[str]]:
    raw_path = Path(path) if path else workspace_root
    if not raw_path.is_absolute():
        raw_path = workspace_root / raw_path

    try:
        resolved = raw_path.resolve(strict=False)
    except OSError as exc:
        return None, f"Error: Unable to resolve path {raw_path}: {exc}"

    if not allow_workspace_escape:
        try:
            resolved.relative_to(workspace_root)
        except ValueError:
            return None, f"Error: Path is outside the workspace: {resolved}"

    return resolved, None


def _load_project_context(loader: Optional[ProjectContextLoader], path: Path) -> None:
    if loader is None:
        return
    try:
        loader(path)
    except Exception:
        return


class GlobTool(BaseTool):
    """Fast file pattern matching tool"""

    name = "Glob"
    read_only = True
    description = """- Fast file pattern matching tool that works with any codebase size
- Supports glob patterns like "**/*.py" or "src/**/*.py"
- Returns matching file paths sorted by modification time
- Use this tool when you need to find files by name patterns
- You have the capability to call multiple tools in a single response"""

    parameters = {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": "The glob pattern to match files against"
            },
            "path": {
                "type": "string",
                "description": "The directory to search in. If not specified, the current working directory will be used."
            }
        },
        "required": ["pattern"],
        "additionalProperties": False
    }

    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        project_context_loader: Optional[ProjectContextLoader] = None,
        allow_workspace_escape: bool = False,
    ):
        self.workspace_root = Path(workspace_root or _default_workspace_root()).resolve()
        self.project_context_loader = project_context_loader
        self.allow_workspace_escape = allow_workspace_escape

    async def execute(self, pattern: str, path: Optional[str] = None) -> str:
        search_path, error = _resolve_search_path(
            path,
            self.workspace_root,
            self.allow_workspace_escape,
        )
        if error:
            return error
        if search_path is None:
            return f"Error: Invalid path: {path}"
        _load_project_context(self.project_context_loader, search_path)

        try:
            full_pattern = str(search_path / pattern)
            matches = [Path(match).resolve(strict=False) for match in glob.glob(full_pattern, recursive=True)]

            valid_matches = []
            for m in set(matches):
                try:
                    mtime = m.stat().st_mtime
                except (OSError, FileNotFoundError):
                    mtime = 0
                valid_matches.append((m, mtime))
            matches = [m for m, _ in sorted(valid_matches, key=lambda x: x[1], reverse=True)]

            if not matches:
                return f"No files found matching pattern: {pattern}"

            return "\n".join(str(match) for match in matches)
        except Exception as exc:
            return f"Error executing glob search: {exc}"


class GrepTool(BaseTool):
    """Powerful search tool for finding patterns in file contents"""

    name = "Grep"
    read_only = True
    description = """A powerful search tool for finding patterns in file contents

Usage:
- Supports full regex syntax (e.g., "log.*Error", "def\\s+\\w+")
- Filter files with glob parameter (e.g., "*.py", "**/*.py")
- Output modes: "content" shows matching lines, "files_with_matches" shows only file paths (default), "count" shows match counts
- Pattern syntax: literal braces need escaping"""

    parameters = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "The regular expression pattern to search for in file contents"},
            "path": {"type": "string", "description": "File or directory to search in. Defaults to current working directory."},
            "glob": {"type": "string", "description": "Glob pattern to filter files (e.g. \"*.py\", \"*.{py,pyx}\")"},
            "output_mode": {
                "type": "string",
                "enum": ["content", "files_with_matches", "count"],
                "description": "Output mode: \"content\" shows matching lines, \"files_with_matches\" shows file paths, \"count\" shows match counts. Defaults to \"files_with_matches\"."
            },
            "context_lines": {"type": "number", "description": "Number of lines to show before and after each match. Requires output_mode: \"content\"."},
            "line_numbers": {"type": "boolean", "description": "Show line numbers in output. Requires output_mode: \"content\"."},
            "case_insensitive": {"type": "boolean", "description": "Case insensitive search"},
            "head_limit": {"type": "number", "description": "Limit output to first N lines/entries"}
        },
        "required": ["pattern"],
        "additionalProperties": False
    }

    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        project_context_loader: Optional[ProjectContextLoader] = None,
        allow_workspace_escape: bool = False,
    ):
        self.workspace_root = Path(workspace_root or _default_workspace_root()).resolve()
        self.project_context_loader = project_context_loader
        self.allow_workspace_escape = allow_workspace_escape

    def _iter_files(self, search_path: Path, glob_pattern: Optional[str]) -> list[Path]:
        if search_path.is_file():
            return [search_path]
        if glob_pattern:
            matches = glob.glob(str(search_path / glob_pattern), recursive=True)
            result = []
            for match in matches:
                p = Path(match).resolve(strict=False)
                if p.is_file():
                    try:
                        if len(p.relative_to(search_path).parts) > 20:
                            continue
                    except ValueError:
                        continue
                    result.append(p)
            return result

        result = []
        for root, dirs, files in os.walk(search_path, followlinks=False):
            dirs[:] = [d for d in dirs if d != ".git"]
            rel_root = Path(root)
            try:
                depth = len(rel_root.relative_to(search_path).parts)
            except ValueError:
                continue
            if depth > 20:
                dirs.clear()
                continue
            for f in files:
                p = Path(root) / f
                if p.is_file():
                    result.append(p)
        return result

    async def execute(
        self,
        pattern: str,
        path: Optional[str] = None,
        glob: Optional[str] = None,
        output_mode: str = "files_with_matches",
        context_lines: Optional[int] = None,
        line_numbers: Optional[bool] = None,
        case_insensitive: Optional[bool] = None,
        head_limit: Optional[int] = None,
    ) -> str:
        search_path, error = _resolve_search_path(
            path,
            self.workspace_root,
            self.allow_workspace_escape,
        )
        if error:
            return error
        if search_path is None:
            return f"Error: Invalid path: {path}"
        _load_project_context(self.project_context_loader, search_path)

        flags = re.IGNORECASE if case_insensitive else 0
        try:
            regex = re.compile(pattern, flags)
        except re.error as exc:
            return f"Error: Invalid regex pattern: {exc}"

        results: list[str] = []
        try:
            files_to_search = sorted(set(self._iter_files(search_path, glob)))
            for file_path in files_to_search:
                try:
                    lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
                except (OSError, UnicodeDecodeError):
                    continue

                file_matches: list[tuple[int, str]] = []
                for line_number, line in enumerate(lines, start=1):
                    if regex.search(line):
                        file_matches.append((line_number, line))

                if not file_matches:
                    continue

                if output_mode == "files_with_matches":
                    results.append(str(file_path))
                elif output_mode == "count":
                    results.append(f"{file_path}:{len(file_matches)}")
                else:
                    if context_lines:
                        ctx = int(context_lines)
                        match_line_nums: set[int] = {ln for ln, _ in file_matches}
                        seen_lines: set[int] = set()
                        for line_number, line in file_matches:
                            if line_numbers:
                                results.append(f"{file_path}:{line_number}:{line}")
                            else:
                                results.append(f"{file_path}:{line}")
                            seen_lines.add(line_number)
                            start = max(1, line_number - ctx)
                            end = min(len(lines), line_number + ctx)
                            for ci in range(start, end + 1):
                                if ci not in seen_lines and ci not in match_line_nums:
                                    seen_lines.add(ci)
                                    prefix = f"{file_path}:{ci}-" if line_numbers else f"{file_path}-"
                                    results.append(f"{prefix}{lines[ci - 1]}")
                    else:
                        for line_number, line in file_matches:
                            if line_numbers:
                                results.append(f"{file_path}:{line_number}:{line}")
                            else:
                                results.append(f"{file_path}:{line}")

            if head_limit is not None:
                results = results[: max(0, int(head_limit))]

            if not results:
                return f"No matches found for pattern: {pattern}"
            return "\n".join(results)
        except Exception as exc:
            return f"Error executing grep search: {exc}"
