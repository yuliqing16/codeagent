from pathlib import Path
import sys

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
async def test_verify_discovers_pytest_command(tmp_path: Path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_demo.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    calls = []

    class FakeProcess:
        returncode = 0
        pid = 12345

        async def communicate(self):
            return b"pytest passed\n", b""

    async def fake_create_subprocess_shell(command, **kwargs):
        calls.append((command, kwargs))
        return FakeProcess()

    monkeypatch.setattr(
        "codeflow.tools.verify.asyncio.create_subprocess_shell",
        fake_create_subprocess_shell,
    )

    tool = VerifyTool(workspace_root=tmp_path)
    result = await tool.execute(timeout=30000)

    assert "Command: python -m pytest tests/ -q" in result or f"Command: {sys.executable} -m pytest tests/ -q" in result
    assert "Verification: passed" in result
    assert calls
    assert calls[0][0] == f"{sys.executable} -m pytest tests/ -q"
    assert calls[0][1]["cwd"] == str(tmp_path)


@pytest.mark.asyncio
async def test_verify_allows_running_in_any_existing_workdir(tmp_path: Path):
    outside = tmp_path.parent
    tool = VerifyTool(workspace_root=tmp_path)

    result = await tool.execute(command="true", workdir=str(outside))

    assert "Verification: passed" in result


@pytest.mark.asyncio
async def test_verify_default_workdir(tmp_path: Path):
    """default_workdir is used when no explicit workdir is provided."""
    skill_dir = tmp_path / "skill"
    skill_dir.mkdir()
    tool = VerifyTool(workspace_root=tmp_path)
    tool.default_workdir = skill_dir

    result = await tool.execute(command="pwd", timeout=30000)

    assert "Verification: passed" in result
    assert str(skill_dir) in result


@pytest.mark.asyncio
async def test_verify_explicit_workdir_overrides_default(tmp_path: Path):
    """Explicit workdir takes precedence over default_workdir."""
    skill_dir = tmp_path / "skill"
    explicit_dir = tmp_path / "explicit"
    skill_dir.mkdir()
    explicit_dir.mkdir()

    tool = VerifyTool(workspace_root=tmp_path)
    tool.default_workdir = skill_dir

    result = await tool.execute(command="pwd", workdir=str(explicit_dir), timeout=30000)

    assert str(explicit_dir) in result
    assert str(skill_dir) not in result
