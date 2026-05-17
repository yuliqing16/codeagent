import pytest
from pathlib import Path

from codeflow.tools.shell import ShellExecTool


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
    tool = ShellExecTool(timeout_ms=1000, blocked_commands=[])
    result = await tool.execute(command="sleep 10")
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
    result = await tool.execute(command="sleep 1", timeout=100)

    assert "timed out" in result.lower()
