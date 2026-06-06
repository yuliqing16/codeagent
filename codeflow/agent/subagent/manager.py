"""SubAgentSystem — top-level facade for the subagent subsystem."""

from __future__ import annotations

import asyncio
from typing import Callable, Optional
from codeflow.agent.subagent.types import (
    AgentStatus,
    SubAgentTaskHandle,
    SubAgentResult,
    SubAgentEvent,
    InterAgentMessage,
)
from codeflow.agent.subagent.registry import AgentRegistry
from codeflow.agent.subagent.thread import SubAgentThread
from codeflow.agent.subagent.role import AgentRoleLoader
from codeflow.agent.subagent.channel import MessageChannel
from codeflow.agent.subagent.watcher import CompletionWatcher
from codeflow.agent.subagent.context import ForkContext
from codeflow.agent.context import ContextManager
from codeflow.model.client import OpenAIClient
from codeflow.tools.registry import ToolRegistry
from codeflow import debug


class SubAgentSystem:
    _ALWAYS_EXCLUDED_TOOLS = {
        "Agent",
        "spawn_agent",
        "wait_agents",
        "send_message",
        "followup_task",
        "close_agent",
        "list_agents",
        "AskUserQuestion",
        "EnterPlanMode",
        "ExitPlanMode",
        "Skill",
        "activate_skill",
        "Monitor",
    }

    def __init__(
        self,
        model_client: OpenAIClient,
        role_loader: AgentRoleLoader,
        max_threads: int = 6,
        max_depth: int = 1,
        default_max_turns: int = 50,
        default_timeout: float = 1800.0,
        on_event: Optional[Callable[[SubAgentEvent], None]] = None,
        create_subagent_context: Optional[Callable[[], ContextManager]] = None,
        create_subagent_tool_registry: Optional[Callable[[ContextManager], ToolRegistry]] = None,
        parent_messages: list | Callable[[], list] | None = None,
    ) -> None:
        self.model_client = model_client
        self.role_loader = role_loader
        max_threads = int(max_threads) if isinstance(max_threads, (int, float)) else 6
        max_depth = int(max_depth) if isinstance(max_depth, (int, float)) else 1
        self.default_max_turns = int(default_max_turns) if isinstance(default_max_turns, (int, float)) else 50
        self.default_timeout = float(default_timeout) if isinstance(default_timeout, (int, float)) else 1800.0
        self._registry = AgentRegistry(max_threads=max_threads, max_depth=max_depth)
        self._channel = MessageChannel()
        self._watcher = CompletionWatcher(channel=self._channel, registry=self._registry)
        self._on_event = on_event
        self._create_subagent_context = create_subagent_context or (lambda: ContextManager())
        self._create_subagent_tool_registry = create_subagent_tool_registry or (lambda _: ToolRegistry())
        self._parent_messages = parent_messages or []
        self._results: dict[str, SubAgentResult] = {}

    async def spawn(self, message: str, agent_type: str = "general-purpose", **overrides) -> SubAgentTaskHandle:
        task_id = await self._registry.reserve(None, agent_type)

        try:
            config = self.role_loader.resolve(agent_type, model_client=self.model_client)
            for key, value in overrides.items():
                if key in {"max_turns", "timeout"}:
                    continue
                if hasattr(config, key) and value is not None:
                    object.__setattr__(config, key, value)
            config.max_turns = self.default_max_turns
            config.timeout = self.default_timeout

            context = self._create_subagent_context()
            if config.instructions:
                context.add_system_overlay(config.instructions, tag=f"subagent:{config.name}")

            forked = ForkContext.from_parent_messages(
                self._current_parent_messages(),
                fork_turns=config.fork_turns,
            )
            context.conversation_layer.messages.extend(forked)

            tools = self._create_subagent_tool_registry(context)
            config.tools = self._effective_tool_names(tools, config.tools, config.allow_writes)

            self._channel.ensure_queue(task_id)

            thread = SubAgentThread(
                task_id=task_id,
                model_client=self.model_client,
                tool_registry=tools,
                config=config,
                context=context,
                on_event=self._on_event,
                message_provider=lambda tid=task_id: self._channel.drain(tid),
            )

            await self._registry.register(task_id, thread)

            asyncio.create_task(self._run_and_watch(task_id, thread, message))

            return self._registry.get_handle(task_id)
        except Exception:
            await self._registry.unregister(task_id)
            self._channel.cleanup(task_id)
            raise

    def _current_parent_messages(self) -> list:
        if callable(self._parent_messages):
            try:
                return list(self._parent_messages())
            except Exception:
                return []
        return list(self._parent_messages)

    def _effective_tool_names(
        self,
        registry: ToolRegistry,
        requested_tools: list[str] | None,
        allow_writes: bool,
    ) -> list[str]:
        names = registry.list_names() if requested_tools is None else [
            str(name) for name in requested_tools
        ]
        effective: list[str] = []
        seen: set[str] = set()
        for name in names:
            if name in seen:
                continue
            seen.add(name)
            tool = registry.get(name)
            if tool is None:
                continue
            if name in self._ALWAYS_EXCLUDED_TOOLS:
                continue
            if not allow_writes and self._is_write_or_process_tool(tool):
                continue
            effective.append(name)
        return effective

    @staticmethod
    def _is_write_or_process_tool(tool) -> bool:
        return bool(
            getattr(tool, "mutates_files", False)
            or getattr(tool, "runs_process", False)
        )

    async def _run_and_watch(self, task_id: str, thread: SubAgentThread, message: str) -> None:
        try:
            result = await thread.run(message)
            self._results[task_id] = result
        except Exception as exc:
            debug.log_error(exc, f"SubAgentThread {task_id} run failed")
            self._results[task_id] = SubAgentResult(
                task_id=task_id, content="", success=False, error=str(exc),
            )
        finally:
            await self._registry.unregister(task_id)
            self._channel.cleanup(task_id)

    async def wait_completion(self, task_id: str, timeout: float = 300) -> SubAgentResult:
        thread = self._registry._slots.get(task_id)
        if thread is not None:
            try:
                await asyncio.wait_for(thread.wait_until_terminal(), timeout=timeout)
            except asyncio.TimeoutError:
                return SubAgentResult(
                    task_id=task_id,
                    content="",
                    success=False,
                    error=f"Timed out waiting for subagent after {timeout}s",
                    tool_calls_count=thread._tool_calls_count,
                    turns_used=thread._turns_used,
                    files_read=list(thread._files_read),
                    files_changed=list(thread._files_changed),
                )
            # Prefer the real SubAgentResult captured by thread.run() which
            # contains the actual error message and content.
            if thread._result is not None:
                return thread._result
            return SubAgentResult(
                task_id=task_id,
                content=thread.build_bridge_summary(),
                success=thread.status == AgentStatus.COMPLETED,
                error=str(thread.status) if thread.status != AgentStatus.COMPLETED else None,
                tool_calls_count=thread._tool_calls_count,
                turns_used=thread._turns_used,
                files_read=list(thread._files_read),
                files_changed=list(thread._files_changed),
            )

        # Thread already unregistered — wait briefly for the stored result
        # to appear in _results (written by _run_and_watch before unregister).
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            stored = self._results.get(task_id)
            if stored is not None:
                return stored
            await asyncio.sleep(0.05)

        return SubAgentResult(
            task_id=task_id, content="", success=False,
            error="Agent unregistered before completion",
        )

    async def send_message(self, task_id: str, content: str, trigger_turn: bool = False) -> None:
        thread = self._registry._slots.get(task_id)
        if thread is not None and trigger_turn:
            thread.add_parent_message(content)
            return
        msg = InterAgentMessage(source_id="parent", target_id=task_id, content=content, trigger_turn=trigger_turn)
        await self._channel.send(msg)

    async def close_agent(self, task_id: str) -> None:
        await self._registry.cancel_subtree(task_id)

    def list_agents(self) -> list[SubAgentTaskHandle]:
        return self._registry.list_active()

    def list_waitable_task_ids(self) -> list[str]:
        task_ids: list[str] = []
        seen: set[str] = set()
        for handle in self.list_agents():
            if handle.task_id in seen:
                continue
            seen.add(handle.task_id)
            task_ids.append(handle.task_id)
        for task_id in self._results:
            if task_id in seen:
                continue
            seen.add(task_id)
            task_ids.append(task_id)
        return task_ids

    async def cancel_all(self) -> None:
        for handle in list(self._registry.list_active()):
            await self._registry.cancel_subtree(handle.task_id)
