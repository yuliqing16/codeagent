"""Shell command execution tool"""

import asyncio
from typing import Optional
from codeflow.tools.base import BaseTool


class BashTool(BaseTool):
    """Execute bash commands"""
    
    name = "Bash"
    description = """Executes a given bash command in a persistent shell session with optional timeout, ensuring proper handling and security measures.

Usage notes:
  - The command argument is required.
  - You can specify an optional timeout in milliseconds (up to 600000ms / 10 minutes).
  - It is very helpful if you write a clear, concise description of what this command does in 5-10 words.
  - When issuing multiple commands, use the ';' or '&&' operator to separate them.
  - Try to maintain your current working directory throughout the session by using absolute paths.
  - ALWAYS prefer using dedicated tools (Glob, Grep, Read) over bash commands for file operations.

# Running tests
When running tests, use the project's test command:
- Python: pytest tests/ -v
- Python with coverage: pytest tests/ -v --cov

# Committing changes with git
When creating a git commit:
1. Run git status and git diff to understand changes
2. Run git log to see recent commit message style
3. Draft a concise commit message focusing on the "why"
4. Add files and commit with HEREDOC format

Important notes:
- NEVER update the git config
- DO NOT push to the remote repository unless the user explicitly asks
- If there are no changes to commit, do not create an empty commit"""
    
    parameters = {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The command to execute"
            },
            "timeout": {
                "type": "number",
                "description": "Optional timeout in milliseconds (max 600000)"
            },
            "description": {
                "type": "string",
                "description": "Clear, concise description of what this command does in 5-10 words"
            }
        },
        "required": ["command"],
        "additionalProperties": False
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
    
    async def execute(self, command: str, timeout: Optional[float] = None, description: Optional[str] = None) -> str:
        # Check blocked commands
        if self._is_blocked(command):
            return f"Error: Command blocked for safety: {command}"
        
        # Convert timeout from milliseconds to seconds if provided
        timeout_seconds = (timeout / 1000) if timeout else self.timeout
        
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=timeout_seconds
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()  # Wait for process to fully terminate
                return f"Error: Command timed out after {timeout_seconds}s"
            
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


# Legacy alias
ShellExecTool = BashTool
