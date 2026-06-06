"""SubAgentThread — isolated asyncio Task wrapping a model->tool loop."""

from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable, Optional
from codeflow.agent.subagent.types import (
    AgentStatus,
    AgentRoleConfig,
    SubAgentResult,
    SubAgentEvent,
    InterAgentMessage,
)
from codeflow.agent.subagent.lifecycle import is_terminal
from codeflow.agent.context import ContextManager, ToolCall
from codeflow.agent.tool_execution import (
    aggregate_tool_call_chunks,
    parse_tool_arguments,
    run_tool_batch,
    run_tool,
)
from codeflow.model.client import OpenAIClient
from codeflow.tools.registry import ToolRegistry
from codeflow import debug


class SubAgentThread:
    def __init__(
        self,
        task_id: str,
        model_client: OpenAIClient,
        tool_registry: ToolRegistry,
        config: AgentRoleConfig,
        context: ContextManager,
        on_event: Optional[Callable[[SubAgentEvent], None]] = None,
        message_provider: Optional[Callable[[], Awaitable[list[InterAgentMessage]]]] = None,
    ) -> None:
        self.task_id = task_id
        self.model_client = model_client
        self.tool_registry = tool_registry
        self.config = config
        self.context = context
        self.on_event = on_event
        self._message_provider = message_provider
        self.status = AgentStatus.INITIALIZING
        self._cancelled = False
        self._terminal = asyncio.Event()
        self._start_time = time.time()
        self._tool_calls_count = 0
        self._turns_used = 0
        self._files_read: list[str] = []
        self._files_changed: list[str] = []
        self._result: SubAgentResult | None = None

    def cancel(self) -> None:
        self._cancelled = True

    def add_parent_message(self, content: str) -> None:
        content = (content or "").strip()
        if not content:
            return
        self.context.add_message("user", f"Message from parent:\n{content}")

    def _emit_event(self, event_type: str, data: dict | None = None) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event(SubAgentEvent(
                task_id=self.task_id,
                event_type=event_type,
                data=data or {},
                description=self.config.description,
                subagent_type=self.config.name,
            ))
        except Exception as exc:
            debug.log_error(exc, "SubAgentThread on_event callback error")

    async def wait_until_terminal(self) -> None:
        await self._terminal.wait()

    def _mark_terminal(self) -> None:
        self._terminal.set()

    async def _drain_parent_messages(self) -> None:
        if self._message_provider is None:
            return
        try:
            messages = await self._message_provider()
        except Exception as exc:
            debug.log_error(exc, "SubAgentThread message drain failed")
            return
        for message in messages:
            self.add_parent_message(message.content)

    async def run(self, input_text: str) -> SubAgentResult:
        self.status = AgentStatus.RUNNING
        self._emit_event("started", {"max_turns": self.config.max_turns})

        try:
            self._result = await asyncio.wait_for(
                self._run_internal(input_text),
                timeout=self.config.timeout,
            )
            return self._result
        except asyncio.TimeoutError:
            self.status = AgentStatus.TIMED_OUT
            self._emit_event("timeout", {"timeout": self.config.timeout})
            self._mark_terminal()
            self._result = SubAgentResult(
                task_id=self.task_id, content="", success=False, error="Timeout",
                tool_calls_count=self._tool_calls_count, turns_used=self._turns_used,
                files_read=list(self._files_read), files_changed=list(self._files_changed),
            )
            return self._result
        except Exception as e:
            self.status = AgentStatus.ERRORED
            self._emit_event("error", {"error": str(e)})
            self._mark_terminal()
            self._result = SubAgentResult(
                task_id=self.task_id, content="", success=False, error=str(e),
                tool_calls_count=self._tool_calls_count, turns_used=self._turns_used,
                files_read=list(self._files_read), files_changed=list(self._files_changed),
            )
            return self._result

    async def _run_internal(self, input_text: str) -> SubAgentResult:
        self.context.add_message("user", input_text)

        for turn in range(self.config.max_turns):
            if self._cancelled:
                self.status = AgentStatus.CANCELLED
                self._emit_event("cancelled", {})
                self._mark_terminal()
                return SubAgentResult(
                    task_id=self.task_id, content="", success=False, error="Cancelled",
                    tool_calls_count=self._tool_calls_count, turns_used=self._turns_used,
                    files_read=list(self._files_read), files_changed=list(self._files_changed),
                )

            self._turns_used = turn + 1
            self._emit_event("turn", {"turn": turn + 1})
            await self._drain_parent_messages()

            if self.context.should_compress():
                try:
                    await self.context.auto_compress(self.model_client)
                except Exception as exc:
                    debug.log_error(exc, "SubAgentThread auto-compress failed")

            messages = self.context.build_messages()
            tools = self._get_tools()

            chunk_calls: list[dict] = []
            full_content = ""
            is_tool_turn = False

            async for chunk in self.model_client.stream(
                messages,
                tools=tools,
                model=self.config.model,
            ):
                if self._cancelled:
                    break
                if chunk.content:
                    full_content += chunk.content
                    self._emit_event("streaming", {"content": chunk.content})

                chunk_tc = chunk.tool_calls or ([chunk.tool_call] if chunk.tool_call else [])
                if chunk_tc:
                    is_tool_turn = True
                    chunk_calls.extend(chunk_tc)
                if chunk.finish_reason == "tool_calls":
                    is_tool_turn = True

            if self._cancelled:
                self.status = AgentStatus.CANCELLED
                self._emit_event("cancelled", {})
                self._mark_terminal()
                return SubAgentResult(
                    task_id=self.task_id, content=full_content, success=False, error="Cancelled",
                    tool_calls_count=self._tool_calls_count, turns_used=self._turns_used,
                    files_read=list(self._files_read), files_changed=list(self._files_changed),
                )

            ordered = aggregate_tool_call_chunks(chunk_calls)

            if is_tool_turn and ordered:
                tool_call_objs = [
                    ToolCall(id=tc["id"], type="function", name=tc["name"], arguments=tc["arguments"])
                    for tc in ordered
                ]
                self.context.add_message("assistant", full_content or None, tool_calls=tool_call_objs)

                allowed = set(self.config.tools) if self.config.tools is not None else None
                self._tool_calls_count += len(ordered)
                results = await self._execute_tool_batch(ordered, allowed_tools=allowed)
                for tc, result in zip(ordered, results):
                    self._track_tool_fact(tc, result)
                    self.context.add_message("tool", result, tool_call_id=tc["id"])
                continue

            if full_content:
                self.context.add_message("assistant", full_content)

            self.status = AgentStatus.COMPLETED
            self._emit_event("completed", {
                "content_length": len(full_content),
                "result_preview": full_content[:200],
            })
            self._mark_terminal()
            return SubAgentResult(
                task_id=self.task_id, content=full_content, success=True,
                tool_calls_count=self._tool_calls_count, turns_used=self._turns_used,
                files_read=list(self._files_read), files_changed=list(self._files_changed),
            )

        # Max turns reached — still return whatever the subagent produced
        # so the caller gets useful partial results instead of nothing.
        self.status = AgentStatus.COMPLETED
        summary = self.build_bridge_summary()
        self._emit_event("max_turns", {"max_turns": self.config.max_turns})
        self._emit_event("completed", {
            "content_length": len(summary),
            "result_preview": summary[:200],
        })
        self._mark_terminal()
        self._result = SubAgentResult(
            task_id=self.task_id, content=summary, success=True,
            error=f"Max turns ({self.config.max_turns}) reached",
            tool_calls_count=self._tool_calls_count, turns_used=self._turns_used,
            files_read=list(self._files_read), files_changed=list(self._files_changed),
        )
        return self._result

    def _get_tools(self):
        if self.config.tools is None:
            return self.tool_registry.to_openai_tools()
        filtered = []
        for name in self.config.tools:
            tool = self.tool_registry.get(name)
            if tool:
                filtered.append(tool.to_openai_spec())
        return filtered if filtered else None

    async def _execute_tool_batch(self, tool_calls: list[dict], allowed_tools=None):
        async def do(tc):
            name = tc.get("name") or ""
            args, _ = parse_tool_arguments(name, tc.get("arguments"))
            target = self._extract_target(args) if isinstance(args, dict) else ""
            self._emit_event("tool_start", {
                "name": name,
                "call_id": tc.get("id", ""),
                "target": target,
            })
            result = await run_tool(
                tool_call=tc, tool_registry=self.tool_registry,
                allowed_tools=allowed_tools, default_timeout_ms=300_000,
            )
            is_err = result.lower().startswith("error")
            self._emit_event("tool_end", {
                "name": name,
                "call_id": tc.get("id", ""),
                "target": target,
                "is_error": is_err,
                "result_length": len(result),
            })
            return result

        return await run_tool_batch(tool_calls=tool_calls, tool_registry=self.tool_registry, execute_tool=do)

    def _track_tool_fact(self, tool_call: dict, result: str) -> None:
        name = tool_call.get("name") or ""
        args, _ = parse_tool_arguments(name, tool_call.get("arguments"))
        if not isinstance(args, dict):
            return
        file_path = args.get("file_path") or args.get("path") or args.get("pattern")
        if name in ("Read", "ReadBatch", "Glob", "Grep", "LS") and file_path:
            self._files_read.append(str(file_path))
        elif name in ("Write", "Edit", "MultiEdit", "PatchApply", "RevertOwnChanges") and file_path:
            self._files_changed.append(str(file_path))

    @staticmethod
    def _extract_target(args: dict) -> str:
        for key in ("file_path", "path", "command", "pattern", "query", "url", "glob"):
            if key in args and args.get(key):
                return str(args[key])[:80]
        return ""

    def build_bridge_summary(self) -> str:
        messages = self.context.conversation_layer.messages
        if not messages:
            return f"SubAgent [{self.task_id}]: no activity"

        tool_counts: dict[str, int] = {}
        final_answer = ""
        for msg in messages:
            if msg.role == "assistant" and msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_counts[tc.name] = tool_counts.get(tc.name, 0) + 1
            if msg.role == "assistant" and msg.content and not msg.tool_calls:
                final_answer = msg.content

        parts = [f"SubAgent [{self.task_id}]:"]
        if self.config.description:
            parts[0] = f"SubAgent [{self.task_id}] '{self.config.description}':"
        if tool_counts:
            parts.append("tools: " + ", ".join(
                f"{n}" + (f"x{c}" if c > 1 else "")
                for n, c in sorted(tool_counts.items())
            ))
        if self._files_changed:
            parts.append("files: " + ", ".join(sorted(set(self._files_changed))))
        if final_answer:
            truncated = final_answer[:300]
            if len(final_answer) > 300:
                truncated += "..."
            parts.append(f"result: {truncated}")
        return "\n".join(parts)
