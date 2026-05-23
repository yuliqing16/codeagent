from __future__ import annotations

import asyncio
import os
import signal
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from codeflow.tools.base import BaseTool


@dataclass
class BackgroundTask:
    task_id: str
    process: asyncio.subprocess.Process
    command: str
    stdout_buffer: deque = field(default_factory=lambda: deque(maxlen=5000))
    stderr_buffer: deque = field(default_factory=lambda: deque(maxlen=5000))
    started_at: float = field(default_factory=time.time)


class BackgroundTaskManager:
    def __init__(self) -> None:
        self._tasks: dict[str, BackgroundTask] = {}
        self._counter: int = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"bg:{self._counter}"

    async def start(self, command: str, workdir: Optional[str] = None) -> str:
        task_id = self._next_id()
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=workdir,
            start_new_session=True,
        )
        task = BackgroundTask(task_id=task_id, process=proc, command=command)
        self._tasks[task_id] = task
        asyncio.ensure_future(self._drain(task))
        return task_id

    async def _drain(self, task: BackgroundTask) -> None:
        async def _read_stream(stream: Optional[asyncio.StreamReader], buffer: deque) -> None:
            if stream is None:
                return
            while True:
                line = await stream.readline()
                if not line:
                    break
                buffer.append(line.decode("utf-8", errors="replace").rstrip("\n"))

        await asyncio.gather(
            _read_stream(task.process.stdout, task.stdout_buffer),
            _read_stream(task.process.stderr, task.stderr_buffer),
        )
        await task.process.wait()

    async def read(self, task_id: str, lines: int = 50) -> str:
        task = self._tasks.get(task_id)
        if task is None:
            return f"Error: Background task {task_id} not found"
        stdout_lines = list(task.stdout_buffer)
        stderr_lines = list(task.stderr_buffer)
        stdout_tail = stdout_lines[-lines:] if len(stdout_lines) > lines else stdout_lines
        stderr_tail = stderr_lines[-lines:] if len(stderr_lines) > lines else stderr_lines
        if task.process.returncode is not None:
            status = f"exit code {task.process.returncode}"
        else:
            status = "running"
        elapsed = time.time() - task.started_at
        header = f"[{task_id}] {status} (elapsed {elapsed:.1f}s)"
        sections = [header]
        if stdout_tail:
            sections.append("\n".join(stdout_tail))
        if stderr_tail:
            sections.append("--- stderr ---")
            sections.append("\n".join(stderr_tail))
        return "\n".join(sections)

    async def stop(self, task_id: str, sig: str = "SIGTERM") -> str:
        task = self._tasks.get(task_id)
        if task is None:
            return f"Error: Background task {task_id} not found"
        if task.process.returncode is not None:
            return f"{task_id}: process already exited (exit code {task.process.returncode})"
        sig_map = {
            "SIGTERM": signal.SIGTERM,
            "SIGKILL": signal.SIGKILL,
            "SIGINT": signal.SIGINT,
        }
        sig_value = sig_map.get(sig, signal.SIGTERM)
        pid = task.process.pid
        try:
            os.killpg(pid, sig_value)
        except ProcessLookupError:
            return f"{task_id}: process already exited"
        except PermissionError:
            return f"{task_id}: permission denied sending signal to process group"
        try:
            await asyncio.wait_for(task.process.wait(), timeout=5)
            return f"{task_id}: stopped with exit code {task.process.returncode}"
        except asyncio.TimeoutError:
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            await task.process.wait()
            return f"{task_id}: killed (SIGKILL after timeout)"

    def list(self) -> str:
        if not self._tasks:
            return "No background tasks"
        entries = []
        for task in self._tasks.values():
            if task.process.returncode is not None:
                status = f"exit code {task.process.returncode}"
            else:
                status = "running"
            elapsed = time.time() - task.started_at
            entries.append(f"{task.task_id}  {status}  {elapsed:.1f}s  {task.command}")
        return "\n".join(entries)

    async def cleanup(self) -> None:
        for task_id in list(self._tasks.keys()):
            await self.stop(task_id)


class MonitorTool(BaseTool):
    name = "Monitor"
    read_only = True
    description = "Reads output from and controls background shell tasks. Actions: read, stop, list. Background tasks are started via Bash with run_in_background=true."
    parameters = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["read", "stop", "list"],
                "description": "Action to perform on background task",
            },
            "task_id": {
                "type": "string",
                "description": "ID of the background task (required for read and stop)",
            },
            "lines": {
                "type": "number",
                "description": "Number of recent lines to read (default 50)",
            },
            "sig": {
                "type": "string",
                "description": "Signal to send when stopping (default SIGTERM)",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, bg_manager: BackgroundTaskManager) -> None:
        self._bg_manager = bg_manager

    async def execute(
        self,
        action: str,
        task_id: Optional[str] = None,
        lines: int = 50,
        sig: str = "SIGTERM",
    ) -> str:
        if action == "read":
            if task_id is None:
                return "Error: task_id is required for read action"
            return await self._bg_manager.read(task_id, lines=lines)
        if action == "stop":
            if task_id is None:
                return "Error: task_id is required for stop action"
            return await self._bg_manager.stop(task_id, sig=sig)
        if action == "list":
            return self._bg_manager.list()
        return f"Error: unknown action {action}"
