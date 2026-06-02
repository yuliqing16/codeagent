"""Verification tool for test and check commands."""

from __future__ import annotations

import asyncio
import os
import shlex
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from codeflow.tools.base import BaseTool


@dataclass
class VerificationStatus:
    last_status: str = "not_run"
    last_command: str = ""
    last_output: str = ""
    last_elapsed_ms: float = 0.0
    updated_at: float = 0.0


class VerifyTool(BaseTool):
    """Run a project verification command and record the last status."""

    name = "Verify"
    runs_process = True
    description = """Runs a verification command, usually tests or type checks, and records whether it passed. Use after code changes and before final responses. If command is omitted, CodeFlow tries to discover a project test command."""
    parameters = {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "Command to run. If omitted, CodeFlow tries to discover the project test command.",
            },
            "workdir": {
                "type": "string",
                "description": "Absolute working directory inside the workspace. Defaults to workspace root.",
            },
            "timeout": {
                "type": "number",
                "description": "Timeout in milliseconds. Defaults to 300000.",
            },
        },
        "additionalProperties": False,
    }

    def __init__(
        self,
        workspace_root: Path | str,
        tracker: Optional[VerificationStatus] = None,
        default_timeout_ms: int = 300_000,
    ):
        self.workspace_root = Path(workspace_root).resolve()
        self.tracker = tracker or VerificationStatus()
        self.default_timeout_ms = default_timeout_ms
        # Extra directories allowed as workdir in addition to workspace root
        # (mirrors BashTool.allowed_extra_paths for skill support).
        self.allowed_extra_paths: list[Path] = []
        # When set, Verify commands without an explicit workdir will run
        # from this directory instead of the workspace root.  Used by the
        # skill system so that skill-local scripts resolve relative to the
        # skill directory automatically.
        self.default_workdir: Optional[Path] = None

    async def execute(
        self,
        command: Optional[str] = None,
        workdir: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> str:
        # Fall back to skill-local workdir so relative script paths
        # resolve inside the skill directory.
        if workdir is None and self.default_workdir is not None:
            workdir = str(self.default_workdir)
        resolved_workdir, error = self._resolve_workdir(workdir)
        if error:
            return error
        assert resolved_workdir is not None

        display_command = command or self._discover_command(resolved_workdir)
        if not display_command:
            self._record("not_run", "", "No verification command discovered.", 0.0)
            return "Verification: not_run\nNo verification command discovered."
        exec_command = self._normalize_python_command(display_command)

        timeout_ms = int(timeout) if timeout is not None else self.default_timeout_ms
        timeout_ms = max(1, min(timeout_ms, 1_800_000))
        started = time.perf_counter()
        try:
            proc = await asyncio.create_subprocess_shell(
                exec_command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(resolved_workdir),
                start_new_session=True,
            )
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=timeout_ms / 1000,
                )
            except asyncio.TimeoutError:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                except OSError:
                    proc.kill()
                await proc.wait()
                elapsed_ms = (time.perf_counter() - started) * 1000
                output = f"Error: Verification timed out after {timeout_ms}ms"
                self._record("timeout", display_command, output, elapsed_ms)
                return f"Verification: timeout\nCommand: {display_command}\n{output}"

            elapsed_ms = (time.perf_counter() - started) * 1000
            stdout_text = stdout.decode("utf-8", errors="replace") if stdout else ""
            stderr_text = stderr.decode("utf-8", errors="replace") if stderr else ""
            return_code = proc.returncode if proc.returncode is not None else -1
            sections = []
            if stdout_text.strip():
                sections.append(stdout_text.rstrip())
            if stderr_text.strip():
                sections.append(f"--- stderr ---\n{stderr_text.rstrip()}")
            sections.append(f"--- exit code: {return_code} ---")
            output = "\n".join(sections)
            status = "passed" if return_code == 0 else "failed"
            self._record(status, display_command, output, elapsed_ms)
            return (
                f"Verification: {status}\n"
                f"Command: {display_command}\n"
                f"Elapsed: {elapsed_ms:.1f}ms\n"
                f"{output}"
            )
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            output = f"Error running verification: {exc}"
            self._record("error", display_command, output, elapsed_ms)
            return f"Verification: error\nCommand: {display_command}\n{output}"

    def _record(self, status: str, command: str, output: str, elapsed_ms: float) -> None:
        self.tracker.last_status = status
        self.tracker.last_command = command
        self.tracker.last_output = output
        self.tracker.last_elapsed_ms = elapsed_ms
        self.tracker.updated_at = time.time()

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
        path = Path(workdir).resolve(strict=False) if workdir else self.workspace_root
        if not path.is_absolute():
            return None, f"Error: Working directory must be an absolute path: {workdir}"
        # Verify runs test commands – allow any workdir as long as it
        # exists, matching the BashTool policy.
        if not path.exists():
            return None, f"Error: Working directory not found: {workdir}"
        if not path.is_dir():
            return None, f"Error: Working directory is not a directory: {workdir}"
        return path, None

    def _discover_command(self, workdir: Path) -> str:
        if (workdir / "pytest.ini").exists() or (workdir / "pyproject.toml").exists():
            if (workdir / "tests").is_dir():
                python = shlex.quote(sys.executable)
                return f"{python} -m pytest tests/ -q"
        if (workdir / "package.json").exists():
            return "npm test"
        if (workdir / "Cargo.toml").exists():
            return "cargo test"
        if (workdir / "go.mod").exists():
            return "go test ./..."
        return ""

    def _normalize_python_command(self, command: str) -> str:
        if not command:
            return command
        try:
            parts = shlex.split(command)
        except ValueError:
            return command
        if not parts or parts[0] != "python":
            return command
        parts[0] = sys.executable
        return " ".join(shlex.quote(part) for part in parts)
