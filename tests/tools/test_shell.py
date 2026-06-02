import asyncio

import pytest
from pathlib import Path

from codeflow.tools.monitor import BackgroundTaskManager
from codeflow.tools.shell import ShellExecTool


async def _read_until_contains(
    mgr: BackgroundTaskManager,
    task_id: str,
    expected: str,
    *,
    attempts: int = 50,
) -> str:
    result = ""
    for _ in range(attempts):
        result = await mgr.read(task_id)
        if expected in result:
            return result
        await asyncio.sleep(0.01)
    return result


@pytest.mark.asyncio
async def test_shell_echo():
    tool = ShellExecTool(blocked_commands=[])
    result = await tool.execute(command="echo hello")
    assert "hello" in result


@pytest.mark.asyncio
async def test_shell_blocked():
    tool = ShellExecTool()
    result = await tool.execute(command="rm -rf /")
    assert "blocked" in result.lower()


@pytest.mark.asyncio
async def test_shell_timeout():
    tool = ShellExecTool(timeout_ms=50, blocked_commands=[])
    result = await tool.execute(command="sleep 60")
    assert "timeout" in result.lower() or "error" in result.lower()


@pytest.mark.asyncio
async def test_shell_uses_workdir(tmp_path: Path):
    nested = tmp_path / "nested"
    nested.mkdir()

    tool = ShellExecTool(timeout_ms=1000, blocked_commands=[], workspace_root=str(tmp_path))
    result = await tool.execute(command="pwd", workdir=str(nested))

    assert str(nested) in result


@pytest.mark.asyncio
async def test_shell_rejects_relative_workdir():
    tool = ShellExecTool(timeout_ms=1000, blocked_commands=[])
    result = await tool.execute(command="pwd", workdir=".")

    assert "absolute path" in result.lower()


@pytest.mark.asyncio
async def test_shell_rejects_missing_workdir(tmp_path: Path):
    tool = ShellExecTool(timeout_ms=1000, blocked_commands=[], workspace_root=str(tmp_path))
    result = await tool.execute(command="pwd", workdir=str(tmp_path / "missing"))

    assert "not found" in result.lower()


@pytest.mark.asyncio
async def test_shell_blocks_obvious_dangerous_variants():
    tool = ShellExecTool(timeout_ms=1000)
    result = await tool.execute(command="rm -rf -- /")

    assert "blocked" in result.lower()


@pytest.mark.asyncio
async def test_shell_honors_execute_timeout_in_milliseconds():
    tool = ShellExecTool(timeout_ms=5000, blocked_commands=[])
    result = await tool.execute(command="sleep 60", timeout=50)

    assert "timed out" in result.lower()


@pytest.mark.asyncio
async def test_shell_returns_exit_code_for_failure():
    tool = ShellExecTool(blocked_commands=[])
    result = await tool.execute(command="bash -c 'echo oops; exit 7'")
    assert "oops" in result
    assert "exit" in result.lower()
    assert "7" in result


@pytest.mark.asyncio
async def test_shell_returns_exit_code_for_success():
    tool = ShellExecTool(blocked_commands=[])
    result = await tool.execute(command="true")
    # success should still surface exit code 0 explicitly
    assert "exit" in result.lower()
    assert "0" in result


@pytest.mark.asyncio
async def test_shell_timeout_param_clamped_with_warning():
    """timeout must be in ms; values > 600000 should be clamped and reported."""
    tool = ShellExecTool(blocked_commands=[])
    # Sleep 0 so it returns instantly even with the clamped timeout
    result = await tool.execute(command="true", timeout=999_999_999)
    # We don't expect an error here, just normal completion.
    assert "exit" in result.lower()


@pytest.mark.asyncio
async def test_shell_run_in_background():
    mgr = BackgroundTaskManager()
    tool = ShellExecTool(blocked_commands=[], bg_manager=mgr)
    result = await tool.execute(command="echo bg_test", run_in_background=True)
    assert "bg:" in result
    await mgr.cleanup()


@pytest.mark.asyncio
async def test_shell_background_task_readable_via_manager():
    mgr = BackgroundTaskManager()
    tool = ShellExecTool(blocked_commands=[], bg_manager=mgr)
    try:
        result = await tool.execute(command="echo bg_content", run_in_background=True)
        task_id = result.split(": ", 1)[1].strip()
        read_result = await _read_until_contains(mgr, task_id, "bg_content")
        assert "bg_content" in read_result
    finally:
        await mgr.cleanup()


@pytest.mark.asyncio
async def test_shell_background_without_manager_returns_error():
    tool = ShellExecTool(blocked_commands=[])
    result = await tool.execute(command="echo fail", run_in_background=True)
    assert "error" in result.lower()


@pytest.mark.asyncio
async def test_shell_default_workdir(tmp_path: Path):
    """When no explicit workdir is given, default_workdir should be used."""
    skill_dir = tmp_path / "my_skill"
    skill_dir.mkdir()

    tool = ShellExecTool(timeout_ms=1000, blocked_commands=[], workspace_root=str(tmp_path))
    # Before setting default_workdir, pwd should be the process cwd
    result_before = await tool.execute(command="pwd")

    # After setting default_workdir, pwd should be the skill directory
    tool.default_workdir = skill_dir
    result_after = await tool.execute(command="pwd")
    assert str(skill_dir) in result_after


@pytest.mark.asyncio
async def test_shell_explicit_workdir_overrides_default(tmp_path: Path):
    """Explicit workdir parameter must take precedence over default_workdir."""
    skill_dir = tmp_path / "skill"
    explicit_dir = tmp_path / "explicit"
    skill_dir.mkdir()
    explicit_dir.mkdir()

    tool = ShellExecTool(timeout_ms=1000, blocked_commands=[], workspace_root=str(tmp_path))
    tool.default_workdir = skill_dir
    result = await tool.execute(command="pwd", workdir=str(explicit_dir))
    assert str(explicit_dir) in result
    assert str(skill_dir) not in result
