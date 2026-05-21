from pathlib import Path

import pytest

from codeflow.eval.runner import (
    EvalTask,
    format_eval_report,
    load_eval_tasks,
    run_eval_tasks,
    write_eval_report,
)


class FakeAgent:
    def __init__(self):
        self.prompts: list[str] = []

    async def run_task(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return "done"


@pytest.mark.asyncio
async def test_eval_runner_executes_agent_and_verification(tmp_path: Path):
    task = EvalTask(
        id="task-1",
        prompt="fix the bug",
        workdir=str(tmp_path),
        verify_command="python -c 'print(\"ok\")'",
    )
    agent = FakeAgent()

    results = await run_eval_tasks([task], agent_factory=lambda task: agent)

    assert len(results) == 1
    assert results[0].id == "task-1"
    assert results[0].success is True
    assert results[0].verification_status == "passed"
    assert "ok" in results[0].verification_output
    assert agent.prompts == ["fix the bug"]


@pytest.mark.asyncio
async def test_eval_runner_marks_failed_verification(tmp_path: Path):
    task = EvalTask(
        id="task-2",
        prompt="fix the bug",
        workdir=str(tmp_path),
        verify_command="python -c 'import sys; sys.exit(9)'",
    )

    results = await run_eval_tasks([task], agent_factory=lambda task: FakeAgent())

    assert results[0].success is False
    assert results[0].verification_status == "failed"
    assert "--- exit code: 9 ---" in results[0].verification_output


def test_load_eval_tasks_from_jsonl(tmp_path: Path):
    tasks_file = tmp_path / "tasks.jsonl"
    tasks_file.write_text(
        '{"id":"a","prompt":"fix a","workdir":"/tmp/a","verify_command":"pytest"}\n'
        '{"id":"b","prompt":"fix b","workdir":"/tmp/b"}\n',
        encoding="utf-8",
    )

    tasks = load_eval_tasks(tasks_file)

    assert [task.id for task in tasks] == ["a", "b"]
    assert tasks[0].verify_command == "pytest"
    assert tasks[1].verify_command == ""


def test_format_eval_report_summarizes_results():
    from codeflow.eval.runner import EvalResult

    report = format_eval_report([
        EvalResult(
            id="a",
            success=True,
            response="done",
            verification_status="passed",
            verification_output="ok",
        ),
        EvalResult(
            id="b",
            success=False,
            response="done",
            verification_status="failed",
            verification_output="bad",
        ),
    ])

    assert "Tasks: 2" in report
    assert "Passed: 1" in report
    assert "a passed" in report
    assert "b failed" in report


def test_write_eval_report_persists_markdown(tmp_path: Path):
    from codeflow.eval.runner import EvalResult

    report_path = tmp_path / "report.md"
    write_eval_report(
        report_path,
        [
            EvalResult(
                id="a",
                success=True,
                response="done",
                verification_status="passed",
                verification_output="ok",
            )
        ],
    )

    content = report_path.read_text(encoding="utf-8")
    assert "CodeFlow Eval Report" in content
    assert "a passed" in content
