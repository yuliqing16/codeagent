import pytest
from codeflow.tools.shell import ShellExecTool


@pytest.mark.asyncio
async def test_shell_echo():
    tool = ShellExecTool(blocked_commands=[])
    result = await tool.execute(command="echo hello")
    assert "hello" in result


@pytest.mark.asyncio
async def test_shell_blocked():
    tool = ShellExecTool(blocked_commands=["rm -rf"])
    result = await tool.execute(command="rm -rf /test")
    assert "blocked" in result.lower()


@pytest.mark.asyncio
async def test_shell_timeout():
    tool = ShellExecTool(timeout=1, blocked_commands=[])
    result = await tool.execute(command="sleep 10")
    assert "timeout" in result.lower() or "error" in result.lower()
