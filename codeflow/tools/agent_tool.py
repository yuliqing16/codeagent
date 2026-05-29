from __future__ import annotations

from typing import Optional
from codeflow.tools.base import BaseTool
from codeflow.agent.subagent.tools import SUBAGENT_TOOL_SCHEMAS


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
                "description": "The type of specialized agent to use: 'general-purpose', 'explore', 'plan', or a custom agent name",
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
                "description": "Allow the subagent to use file-mutating tools. Defaults to false.",
            },
        },
        "required": ["description", "prompt"],
        "additionalProperties": False,
    }

    def __init__(self, subagent_system) -> None:
        self._system = subagent_system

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
        overrides = {}
        if system_prompt:
            overrides["instructions"] = system_prompt
        if tools is not None:
            overrides["tools"] = tools
        if max_turns:
            overrides["max_turns"] = max_turns
        if timeout:
            overrides["timeout"] = float(timeout)
        if allow_writes:
            overrides["allow_writes"] = True

        handle = await self._system.spawn(prompt, agent_type=subagent_type, **overrides)
        result = await self._system.wait_completion(handle.task_id, timeout=float(timeout))
        return result.content if result.success else f"SubAgent failed: {result.error or 'unknown error'}"

    def is_parallel_safe(self, args: dict | None = None) -> bool:
        args = args or {}
        allow_writes = bool(args.get("allow_writes", False))
        return not allow_writes