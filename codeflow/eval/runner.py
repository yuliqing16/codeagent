"""Minimal repeatable evaluation runner for coding-agent tasks."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable, Awaitable, Any

from codeflow.tools.verify import VerificationStatus, VerifyTool


@dataclass(slots=True)
class EvalTask:
    id: str
    prompt: str
    workdir: str
    verify_command: str = ""


@dataclass(slots=True)
class EvalResult:
    id: str
    success: bool
    response: str
    verification_status: str
    verification_output: str


AgentFactory = Callable[[EvalTask], Any]


async def run_eval_tasks(
    tasks: list[EvalTask],
    agent_factory: AgentFactory,
) -> list[EvalResult]:
    results: list[EvalResult] = []
    for task in tasks:
        agent = agent_factory(task)
        response = await agent.run_task(task.prompt)
        tracker = VerificationStatus()
        verify = VerifyTool(Path(task.workdir), tracker=tracker)
        verification_output = await verify.execute(command=task.verify_command or None)
        results.append(
            EvalResult(
                id=task.id,
                success=tracker.last_status == "passed",
                response=response,
                verification_status=tracker.last_status,
                verification_output=verification_output,
            )
        )
    return results


def load_eval_tasks(path: str | Path) -> list[EvalTask]:
    task_path = Path(path)
    if task_path.suffix == ".jsonl":
        tasks = []
        for raw_line in task_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            tasks.append(_task_from_dict(json.loads(line)))
        return tasks
    if task_path.suffix == ".json":
        data = json.loads(task_path.read_text(encoding="utf-8"))
        items = data if isinstance(data, list) else data.get("tasks", [])
        return [_task_from_dict(item) for item in items]
    raise ValueError(f"Unsupported eval task format: {task_path.suffix}")


def format_eval_report(results: list[EvalResult]) -> str:
    passed = sum(1 for result in results if result.success)
    lines = [
        "CodeFlow Eval Report",
        f"Tasks: {len(results)}",
        f"Passed: {passed}",
        f"Failed: {len(results) - passed}",
        "",
    ]
    for result in results:
        status = "passed" if result.success else result.verification_status
        lines.append(f"- {result.id} {status}")
    return "\n".join(lines).rstrip()


def write_eval_report(path: str | Path, results: list[EvalResult]) -> Path:
    report_path = Path(path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(format_eval_report(results) + "\n", encoding="utf-8")
    return report_path


def _task_from_dict(data: dict[str, Any]) -> EvalTask:
    return EvalTask(
        id=str(data["id"]),
        prompt=str(data["prompt"]),
        workdir=str(data["workdir"]),
        verify_command=str(data.get("verify_command", "")),
    )
