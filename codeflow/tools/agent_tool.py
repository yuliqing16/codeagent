from __future__ import annotations

import uuid
from typing import Optional

from codeflow.agent.subagent import SubAgent, SubAgentConfig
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
            tools=tools if tools is not None else self._default_allowed_tools(allow_writes),
            max_turns=max_turns,
            timeout=timeout,
        )
        task_id = str(uuid.uuid4())[:8]
        subagent = SubAgent(
            task_id=task_id,
            model_client=self._agent.model_client,
            tool_registry=self._agent.tools,
            config=config,
        )
        result = await subagent.run(task)

        if not result.success:
            return f"SubAgent failed: {result.error or 'unknown error'}"

        bridge_summary = subagent.create_bridge_summary()
        content = result.content
        if len(content) > 2000:
            content = content[:2000] + "... [truncated]"

        return f"{bridge_summary}\n\n{content}"

    def _default_allowed_tools(self, allow_writes: bool) -> list[str]:
        allowed: list[str] = []
        for name in self._agent.tools.list_names():
            tool = self._agent.tools.get(name)
            if tool is None:
                continue
            if allow_writes:
                allowed.append(name)
                continue
            if getattr(tool, "mutates_files", False):
                continue
            if name == "Bash":
                continue
            if getattr(tool, "read_only", False) or name == "Verify":
                allowed.append(name)
        return allowed
