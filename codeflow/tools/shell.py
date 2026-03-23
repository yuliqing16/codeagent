"""Shell command execution tool"""

import asyncio
from typing import Optional
from codeflow.tools.base import BaseTool


class ShellExecTool(BaseTool):
    """Execute shell commands"""
    
    name = "shell_exec"
    description = "Execute a shell command and return the output"
    parameters = {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The shell command to execute"
            },
            "timeout": {
                "type": "integer",
                "description": "Optional: Timeout in seconds"
            }
        },
        "required": ["command"]
    }
    
    def __init__(
        self,
        timeout: int = 30,
        blocked_commands: Optional[list[str]] = None
    ):
        self.timeout = timeout
        self.blocked_commands = blocked_commands or ["rm -rf /", "mkfs", "dd if=/dev/zero"]
    
    def _is_blocked(self, command: str) -> bool:
        for blocked in self.blocked_commands:
            if blocked in command:
                return True
        return False
    
    async def execute(self, command: str, timeout: Optional[int] = None) -> str:
        # Check blocked commands
        if self._is_blocked(command):
            return f"Error: Command blocked for safety: {command}"
        
        timeout = timeout or self.timeout
        
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()  # Wait for process to fully terminate
                return f"Error: Command timed out after {timeout}s"
            
            output = []
            if stdout:
                output.append(stdout.decode("utf-8", errors="replace"))
            if stderr:
                output.append(stderr.decode("utf-8", errors="replace"))
            
            result = "\n".join(output).strip()
            if not result:
                result = f"(exit code: {proc.returncode})"
            
            return result
            
        except Exception as e:
            return f"Error executing command: {str(e)}"
