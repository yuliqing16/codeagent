from __future__ import annotations

import uuid
from typing import Optional

from codeflow.agent.subagent import SubAgentConfig
from codeflow.tools.base import BaseTool


class AgentTool(BaseTool):

    name = "Agent"
    description = (
        "Spawns a subagent with its own context window to handle a task autonomously. "
        "Use for parallelizable sub-tasks, research/exploration, or isolating risky operations. "
        "The subagent runs to completion and returns a result summary. "
        "Multiple Agent calls in the same turn run in parallel."
    )

    parameters = {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "description": "Task description for the subagent",
            },
            "system_prompt": {
                "type": "string",
                "description": "Override system prompt for the subagent",
            },
            "tools": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Allowed tool names for the subagent",
            },
            "max_turns": {
                "type": "number",
                "description": "Maximum turns the subagent may take",
            },
            "timeout": {
                "type": "number",
                "description": "Timeout in seconds for the subagent",
            },
            "allow_writes": {
                "type": "boolean",
                "description": "Allow the subagent to use file-mutating tools. Defaults to false; read/search/verification tools remain available.",
            },
        },
        "required": ["task"],
        "additionalProperties": False,
    }

    def __init__(self, agent) -> None:
        self._agent = agent

    async def execute(
        self,
        task: str,
        system_prompt: Optional[str] = None,
        tools: Optional[list[str]] = None,
        max_turns: int = 10,
        timeout: int = 300,
        allow_writes: bool = False,
    ) -> str:
        default_prompt = (
            "You are a focused coding assistant. "
            "Complete the assigned task efficiently. "
            "Use available tools as needed. "
            "Return a clear summary of what you did."
        )
        config = SubAgentConfig(
            system_prompt=system_prompt or default_prompt,
            tools=self._allowed_tools_for_request(tools, allow_writes),
            max_turns=max_turns,
            timeout=timeout,
        )
        task_id = str(uuid.uuid4())[:8]
        return await self._agent.run_subagent_task(
            task,
            config=config,
            task_id=task_id,
            stream=False,
        )

    def is_parallel_safe(self, args: dict | None = None) -> bool:
        """Default read-only subagent dispatch can run with same-turn peers."""
        args = args or {}
        allow_writes = bool(args.get("allow_writes", False))
        if allow_writes:
            return False

        requested_tools = args.get("tools")
        if requested_tools is None:
            return True
        if not isinstance(requested_tools, list):
            return False

        allowed_tools = self._allowed_tools_for_request(
            [str(name) for name in requested_tools],
            allow_writes=False,
        )
        return len(allowed_tools) == len(requested_tools)

    def _allowed_tools_for_request(
        self,
        requested_tools: Optional[list[str]],
        allow_writes: bool,
    ) -> list[str]:
        if requested_tools is None:
            return self._default_allowed_tools(allow_writes)

        allowed: list[str] = []
        seen: set[str] = set()
        for raw_name in requested_tools:
            name = str(raw_name)
            if name in seen:
                continue
            if not self._is_allowed_subagent_tool(name, allow_writes):
                continue
            allowed.append(name)
            seen.add(name)
        return allowed

    def _default_allowed_tools(self, allow_writes: bool) -> list[str]:
        allowed: list[str] = []
        for name in self._agent.tools.list_names():
            if self._is_allowed_subagent_tool(name, allow_writes):
                allowed.append(name)
        return allowed

    def _is_allowed_subagent_tool(self, name: str, allow_writes: bool) -> bool:
        tool = self._agent.tools.get(name)
        if tool is None:
            return False
        if allow_writes:
            return True
        if getattr(tool, "mutates_files", False):
            return False
        if name == "Bash":
            return False
        return bool(getattr(tool, "read_only", False) or name == "Verify")
