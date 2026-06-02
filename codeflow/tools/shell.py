"""Shell command execution tool"""

from __future__ import annotations

import asyncio
import os
import re
import signal
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from codeflow.tools.base import BaseTool

if TYPE_CHECKING:
    from codeflow.tools.monitor import BackgroundTaskManager

ProjectContextLoader = Callable[[Path], None]


def _load_project_context(loader: Optional[ProjectContextLoader], path: Path) -> None:
    if loader is None:
        return
    try:
        loader(path)
    except Exception:
        return


class BashTool(BaseTool):
    """Execute bash commands"""

    name = "Bash"
    runs_process = True
    description = """Executes a given bash command as a single shell invocation with optional timeout and working directory.

Usage notes:
 - The command argument is required.
 - You can specify an optional timeout in milliseconds (up to 600000ms / 10 minutes).
 - You can specify an optional absolute workdir for the command.
 - It is very helpful if you write a clear, concise description of what this command does in 5-10 words.
 - ALWAYS prefer using dedicated tools (Glob, Grep, Read) over bash commands for file operations.

Important notes:
 - Commands run in a fresh shell invocation, not a persistent shell session.
 - NEVER update the git config.
 - DO NOT push to the remote repository unless the user explicitly asks.
 - If there are no changes to commit, do not create an empty commit.

Output format:
 - stdout, then optionally an "--- stderr ---" section, then a final "--- exit code: <N> ---" line.
 - Treat any non-zero exit code as failure even if stdout looks normal."""

    parameters = {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The command to execute"
            },
            "timeout": {
                "type": "number",
                "description": "Optional timeout in MILLISECONDS (capped at 600000 = 10min). Pass 30000 for 30s."
            },
            "description": {
                "type": "string",
                "description": "Clear, concise description of what this command does in 5-10 words"
            },
            "workdir": {
                "type": "string",
                "description": "Optional absolute working directory for the command"
            },
            "run_in_background": {
                "type": "boolean",
                "description": "Run the command in the background and return a task ID"
            },
        },
        "required": ["command"],
        "additionalProperties": False,
    }

    def __init__(
        self,
        timeout_ms: Optional[int] = None,
        blocked_commands: Optional[list[str]] = None,
        workspace_root: Optional[Path | str] = None,
        timeout: Optional[float] = None,
        bg_manager: Optional["BackgroundTaskManager"] = None,
        project_context_loader: Optional[ProjectContextLoader] = None,
    ):
        if timeout_ms is None:
            timeout_ms = int(timeout * 1000) if timeout is not None else 30_000
        self.timeout_ms = timeout_ms
        self.default_timeout_ms = max(1, min(timeout_ms + 1_000, 601_000))
        self.blocked_commands = blocked_commands or []
        self.workspace_root = Path(workspace_root).resolve() if workspace_root is not None else Path(os.getcwd()).resolve()
        self.bg_manager = bg_manager
        self.project_context_loader = project_context_loader
        # Extra directories allowed as workdir in addition to workspace root.
        # Used by the skill system so that skill-local scripts can be
        # executed from their own directory.
        self.allowed_extra_paths: list[Path] = []
        # When set, Bash commands without an explicit workdir will run
        # from this directory instead of the process cwd.  Used by the
        # skill system so that skill-local scripts (e.g. "python one.py")
        # resolve relative to the skill directory automatically.
        self.default_workdir: Optional[Path] = None

    def _is_blocked(self, command: str) -> bool:
        normalized = re.sub(r"\s+", " ", command.strip().lower())
        blocked_patterns = [
            r"(^|;|&&|\||\|)\s*rm\s+[^|;&]*\s+/\s*$",
            r"(^|;|&&|\||\|)\s*rm\s+-rf\s+/(\s|$)",
            r"(^|;|&&|\||\|)\s*rm\s+-rf\s+\*(\s|$)",
            r"(^|;|&&|\||\|)\s*mkfs(\.| |\s|$)",
            r"(^|;|&&|\||\|)\s*dd\s+(if|of)=/dev/zero(\s|$)",
            r"(^|;|&&|\||\|)\s*chmod\s+(-[a-zA-Z]*\s+)?(000|777)\s+/(\s|$)",
            r"(^|;|&&|\||\|)\s*(sudo|doas)\s+rm\s+-rf\s+/",
            r"(^|;|&&|\||\|)\s*bash\s+-c\s+.*rm\s+-rf",
        ]
        if any(re.search(pattern, normalized) for pattern in blocked_patterns):
            return True
        if any(blocked.lower() in normalized for blocked in self.blocked_commands):
            return True
        return False

    def _is_allowed_path(self, resolved: Path) -> bool:
        """Check whether *resolved* is inside the workspace or an extra path."""
        try:
            resolved.relative_to(self.workspace_root)
            return True
        except ValueError:
            pass
        for extra in self.allowed_extra_paths:
            try:
                resolved.relative_to(extra)
                return True
            except ValueError:
                pass
        return False

    def _resolve_workdir(self, workdir: Optional[str]) -> tuple[Optional[Path], Optional[str]]:
        if workdir is None:
            return None, None
        path = Path(workdir)
        if not path.is_absolute():
            return None, f"Error: Working directory must be an absolute path: {workdir}"
        try:
            resolved = path.resolve(strict=False)
        except OSError as exc:
            return None, f"Error: Unable to resolve path {workdir}: {exc}"
        # Bash is a general-purpose tool – allow any workdir as long as
        # it exists.  The old workspace-root restriction was overly strict
        # for legitimate use-cases like reading configs, running skill
        # scripts, etc.
        # allowed_extra_paths is still supported for skill integration
        # but is no longer required for basic external path access.
        if not resolved.exists():
            return None, f"Error: Working directory not found: {workdir}"
        if not resolved.is_dir():
            return None, f"Error: Working directory is not a directory: {workdir}"
        return resolved, None

    async def execute(
        self,
        command: str,
        timeout: Optional[float] = None,
        description: Optional[str] = None,
        workdir: Optional[str] = None,
        **kwargs,
    ) -> str:
        del description

        # Fall back to skill-local workdir so relative script paths
        # (e.g. "python one.py") resolve inside the skill directory.
        if workdir is None and self.default_workdir is not None:
            workdir = str(self.default_workdir)

        run_in_background = kwargs.pop("run_in_background", False)

        if run_in_background:
            if self.bg_manager is None:
                return "Error: Background task manager not configured"
            if self._is_blocked(command):
                return f"Error: Command blocked for safety: {command}"
            resolved_workdir, workdir_error = self._resolve_workdir(workdir)
            if workdir_error:
                return workdir_error
            _load_project_context(
                self.project_context_loader,
                resolved_workdir or self.workspace_root,
            )
            task_id = await self.bg_manager.start(
                command,
                workdir=str(resolved_workdir) if resolved_workdir else None,
            )
            return f"Background task started: {task_id}"

        if self._is_blocked(command):
            return f"Error: Command blocked for safety: {command}"

        resolved_workdir, workdir_error = self._resolve_workdir(workdir)
        if workdir_error:
            return workdir_error
        _load_project_context(
            self.project_context_loader,
            resolved_workdir or self.workspace_root,
        )

        timeout_ms = self.timeout_ms if timeout is None else int(timeout)
        timeout_ms = max(1, min(timeout_ms, 600_000))
        timeout_seconds = timeout_ms / 1000

        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(resolved_workdir) if resolved_workdir else None,
                start_new_session=True,
            )

            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_seconds)
            except asyncio.TimeoutError:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                except OSError:
                    proc.kill()
                await proc.wait()
                return f"Error: Command timed out after {timeout_seconds}s"

            stdout_text = stdout.decode("utf-8", errors="replace") if stdout else ""
            stderr_text = stderr.decode("utf-8", errors="replace") if stderr else ""
            return_code = proc.returncode if proc.returncode is not None else -1

            sections = []
            if stdout_text.strip():
                sections.append(stdout_text.rstrip())
            if stderr_text.strip():
                sections.append(f"--- stderr ---\n{stderr_text.rstrip()}")
            sections.append(f"--- exit code: {return_code} ---")
            return "\n".join(sections)
        except Exception as exc:
            return f"Error executing command: {exc}"


ShellExecTool = BashTool
