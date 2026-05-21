from pathlib import Path

import pytest

from codeflow.tools.verify import VerificationStatus, VerifyTool


@pytest.mark.asyncio
async def test_verify_runs_explicit_command_and_records_pass(tmp_path: Path):
    tracker = VerificationStatus()
    tool = VerifyTool(workspace_root=tmp_path, tracker=tracker)

    result = await tool.execute(command="python -c 'print(42)'", timeout=30000)

    assert "Verification: passed" in result
    assert "42" in result
    assert tracker.last_status == "passed"
    assert tracker.last_command == "python -c 'print(42)'"


@pytest.mark.asyncio
async def test_verify_records_failed_command(tmp_path: Path):
    tracker = VerificationStatus()
    tool = VerifyTool(workspace_root=tmp_path, tracker=tracker)

    result = await tool.execute(command="python -c 'import sys; sys.exit(3)'", timeout=30000)

    assert "Verification: failed" in result
    assert "--- exit code: 3 ---" in result
    assert tracker.last_status == "failed"


@pytest.mark.asyncio
async def test_verify_discovers_pytest_command(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_demo.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    tool = VerifyTool(workspace_root=tmp_path)
    result = await tool.execute(timeout=30000)

    assert "Command: python -m pytest tests/ -q" in result
    assert "Verification: passed" in result


@pytest.mark.asyncio
async def test_verify_rejects_outside_workdir(tmp_path: Path):
    outside = tmp_path.parent
    tool = VerifyTool(workspace_root=tmp_path)

    result = await tool.execute(command="true", workdir=str(outside))

    assert "outside the workspace" in result
