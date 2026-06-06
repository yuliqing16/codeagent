from __future__ import annotations

from typing import Optional
from codeflow.tools.base import BaseTool
from codeflow.agent.subagent.tools import SUBAGENT_TOOL_SCHEMAS


class AgentTool(BaseTool):
    name = "Agent"
    description = (
        "Synchronously launch a sub-agent for a CLEARLY INDEPENDENT research "
        "or search task and wait for its summary before continuing.\n\n"
        "IMPORTANT: Agent is synchronous. For multiple background subagents "
        "or user requests such as 'run up to 4 subagents concurrently', use "
        "spawn_agent once per task, then wait_agents with the returned task IDs. "
        "Do not invent task IDs.\n\n"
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
        "- general-purpose: General coding tools; writes/process tools require allow_writes=true\n\n"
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
            "model": {
                "type": "string",
                "description": "Optional model override for the subagent",
            },
            "tools": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Allowed tool names for the subagent (overrides subagent_type defaults)",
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
        model: Optional[str] = None,
        tools: Optional[list[str]] = None,
        allow_writes: bool = False,
    ) -> str:
        overrides = {}
        if system_prompt:
            overrides["instructions"] = system_prompt
        if model:
            overrides["model"] = model
        if tools is not None:
            overrides["tools"] = tools
        overrides["allow_writes"] = bool(allow_writes)

        try:
            handle = await self._system.spawn(prompt, agent_type=subagent_type, **overrides)
        except Exception as exc:
            return f"SubAgent failed: {exc}"
        result = await self._system.wait_completion(
            handle.task_id,
            timeout=getattr(self._system, "default_timeout", 1800),
        )
        return result.content if result.success else f"SubAgent failed: {result.error or 'unknown error'}"

    def is_parallel_safe(self, args: dict | None = None) -> bool:
        args = args or {}
        allow_writes = bool(args.get("allow_writes", False))
        return not allow_writes


class SpawnAgentTool(BaseTool):
    name = "spawn_agent"
    description = (
        "Launch a subagent in the background for a clearly independent task. "
        "Use wait_agents later to collect the result."
    )
    parameters = {
        "type": "object",
        "properties": {
            "message": {
                "type": "string",
                "description": "The task description for the subagent",
            },
            "description": {
                "type": "string",
                "description": "Optional short label for the subagent task",
            },
            "agent_type": {
                "type": "string",
                "description": "Subagent type, such as general-purpose, explore, plan, or a custom agent",
            },
            "subagent_type": {
                "type": "string",
                "description": "Alias for agent_type",
            },
            "model": {
                "type": "string",
                "description": "Optional model override for this subagent",
            },
            "fork_turns": {
                "type": "integer",
                "description": "Parent conversation turns to fork (null=isolated, 0=all)",
            },
            "allow_writes": {
                "type": "boolean",
                "description": "Allow file-mutating or process-running tools. Defaults to false.",
            },
        },
        "required": ["message"],
        "additionalProperties": False,
    }

    def __init__(self, subagent_system) -> None:
        self._system = subagent_system

    async def execute(
        self,
        message: str,
        description: Optional[str] = None,
        agent_type: str = "general-purpose",
        subagent_type: Optional[str] = None,
        model: Optional[str] = None,
        fork_turns: Optional[int] = None,
        allow_writes: bool = False,
    ) -> str:
        del description
        resolved_agent_type = subagent_type or agent_type or "general-purpose"
        overrides = {"allow_writes": bool(allow_writes)}
        if model:
            overrides["model"] = model
        if fork_turns is not None:
            overrides["fork_turns"] = int(fork_turns)
        try:
            handle = await self._system.spawn(
                message,
                agent_type=resolved_agent_type,
                **overrides,
            )
        except Exception as exc:
            return f"Error: SubAgent failed to start: {exc}"
        status = getattr(getattr(handle, "status", None), "value", str(getattr(handle, "status", "")))
        return f"SubAgent started: {handle.task_id}\nPath: {handle.path}\nStatus: {status}"

    def is_parallel_safe(self, args: dict | None = None) -> bool:
        args = args or {}
        return not bool(args.get("allow_writes", False))


class WaitAgentsTool(BaseTool):
    name = "wait_agents"
    read_only = True
    description = "Wait for one or more background subagents to complete and return their results."
    parameters = {
        "type": "object",
        "properties": {
            "targets": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Subagent task IDs to wait for. If omitted or empty, waits for all active or completed subagents.",
            },
            "timeout": {
                "type": "number",
                "description": "Maximum wait time per target in seconds. Defaults to the configured SubAgent timeout.",
            },
        },
        "additionalProperties": False,
    }

    def __init__(self, subagent_system) -> None:
        self._system = subagent_system

    async def execute(self, targets: Optional[list[str]] = None, timeout: Optional[float] = None) -> str:
        if not targets:
            list_waitable = getattr(self._system, "list_waitable_task_ids", None)
            if callable(list_waitable):
                targets = list(list_waitable())
            else:
                targets = [handle.task_id for handle in self._system.list_agents()]
        if not targets:
            return "Error: no subagents to wait for"
        wait_timeout = timeout if timeout is not None else getattr(self._system, "default_timeout", 1800)
        lines: list[str] = []
        for target in targets:
            result = await self._system.wait_completion(str(target), timeout=wait_timeout)
            if result.success:
                lines.append(f"SubAgent {result.task_id}: completed\n{result.content}")
            else:
                lines.append(
                    f"SubAgent {result.task_id}: failed\n{result.error or 'unknown error'}"
                )
        return "\n\n".join(lines)


class SendMessageTool(BaseTool):
    name = "send_message"
    description = "Send a message to a running subagent for its next turn."
    parameters = {
        "type": "object",
        "properties": {
            "target": {"type": "string", "description": "The subagent task ID"},
            "content": {"type": "string", "description": "The message content"},
        },
        "required": ["target", "content"],
        "additionalProperties": False,
    }

    def __init__(self, subagent_system) -> None:
        self._system = subagent_system

    async def execute(self, target: str, content: str) -> str:
        await self._system.send_message(target, content, trigger_turn=False)
        return f"Message queued for SubAgent {target}"


class FollowupTaskTool(SendMessageTool):
    name = "followup_task"
    description = "Send a message to a running subagent and inject it immediately."

    async def execute(self, target: str, content: str) -> str:
        await self._system.send_message(target, content, trigger_turn=True)
        return f"Follow-up sent to SubAgent {target}"


class CloseAgentTool(BaseTool):
    name = "close_agent"
    description = "Close a running subagent and free its resources."
    parameters = {
        "type": "object",
        "properties": {
            "target": {"type": "string", "description": "The subagent task ID"},
        },
        "required": ["target"],
        "additionalProperties": False,
    }

    def __init__(self, subagent_system) -> None:
        self._system = subagent_system

    async def execute(self, target: str) -> str:
        await self._system.close_agent(target)
        return f"Closed SubAgent {target}"


class ListAgentsTool(BaseTool):
    name = "list_agents"
    read_only = True
    description = "List currently active subagents."
    parameters = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }

    def __init__(self, subagent_system) -> None:
        self._system = subagent_system

    async def execute(self) -> str:
        handles = self._system.list_agents()
        if not handles:
            return "No active subagents."
        lines = ["Active subagents:"]
        for handle in handles:
            status = getattr(handle.status, "value", str(handle.status))
            lines.append(f"- {handle.task_id} [{status}] {handle.path}")
        return "\n".join(lines)
