from __future__ import annotations

import uuid
from typing import Optional

from codeflow.agent.subagent import SubAgentConfig, SUBAGENT_TYPES
from codeflow.tools.base import BaseTool


class AgentTool(BaseTool):

    name = "Agent"
    description = (
        "Launch a sub-agent for a CLEARLY INDEPENDENT research or search task.\n\n"
        "IMPORTANT: You must default to using Read, Glob, Grep, and Bash directly.\n"
        "ONLY use Agent when ALL of these conditions are met:\n"
        "1. The task truly cannot be done with direct tool calls\n"
        "2. The task requires searching across many unrelated directories\n"
        "3. The task benefits from an isolated, fresh context\n\n"
        "Do NOT use Agent for:\n"
        "- Reading a few files (use Read)\n"
        "- Searching code patterns (use Grep/Glob)\n"
        "- Running shell commands (use Bash)\n"
        "- Tasks you can complete in 1-2 direct tool calls\n\n"
        "Agent types:\n"
        "- explore: Search & read only (Glob, Grep, Read, LS, Bash)\n"
        "- plan: Architecture analysis (Glob, Grep, Read, LS)\n"
        "- general-purpose: All tools (use sparingly)\n\n"
        "The sub-agent runs autonomously and returns a summary. "
        "Tell it exactly what to find and when to stop."
    )

    parameters = {
        "type": "object",
        "properties": {
            "description": {
                "type": "string",
                "description": "A short (3-5 word) description of the task",
            },
            "prompt": {
                "type": "string",
                "description": "The task for the agent to perform",
            },
            "subagent_type": {
                "type": "string",
                "description": (
                    "The type of specialized agent to use: "
                    "'general-purpose' (all tools), "
                    "'explore' (Glob, Grep, Read, LS, Bash), "
                    "'plan' (Glob, Grep, Read, LS). "
                    "Defaults to 'general-purpose'."
                ),
            },
            "system_prompt": {
                "type": "string",
                "description": "Override system prompt for the subagent",
            },
            "tools": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Allowed tool names for the subagent (overrides subagent_type defaults)",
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
        "required": ["description", "prompt"],
        "additionalProperties": False,
    }

    def __init__(self, agent) -> None:
        self._agent = agent

    async def execute(
        self,
        description: str,
        prompt: str,
        subagent_type: str = "general-purpose",
        system_prompt: Optional[str] = None,
        tools: Optional[list[str]] = None,
        max_turns: int = 3,
        timeout: int = 60,
        allow_writes: bool = False,
    ) -> str:
        type_config = SUBAGENT_TYPES.get(subagent_type, SUBAGENT_TYPES["general-purpose"])

        if tools is None:
            tools = self._resolve_type_tools(type_config, allow_writes)
        else:
            tools = self._allowed_tools_for_request(tools, allow_writes)

        resolved_prompt = system_prompt or type_config["system_prompt"]
        config = SubAgentConfig(
            system_prompt=resolved_prompt,
            tools=tools if tools else None,
            max_turns=max_turns,
            timeout=timeout,
            description=description,
            subagent_type=subagent_type,
        )
        task_id = str(uuid.uuid4())[:8]
        return await self._agent.run_subagent_task(
            prompt,
            config=config,
            task_id=task_id,
            stream=False,
        )

    def _resolve_type_tools(self, type_config: dict, allow_writes: bool) -> list[str]:
        type_tools = type_config.get("tools")
        if type_tools is None:
            return self._default_allowed_tools(allow_writes)
        allowed: list[str] = []
        for name in type_tools:
            if self._is_allowed_subagent_tool(name, allow_writes):
                allowed.append(name)
        return allowed

    def is_parallel_safe(self, args: dict | None = None) -> bool:
        args = args or {}
        allow_writes = bool(args.get("allow_writes", False))
        if allow_writes:
            return False

        subagent_type = str(args.get("subagent_type", ""))
        if subagent_type:
            type_config = SUBAGENT_TYPES.get(subagent_type, {})
            if type_config.get("allow_writes", False):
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
