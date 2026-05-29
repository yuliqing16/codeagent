"""SubAgent system for parallel task execution"""

import asyncio
from dataclasses import dataclass, field
from typing import Optional, Callable, Any
from codeflow.model.client import OpenAIClient, StreamChunk
from codeflow.tools.registry import ToolRegistry
from codeflow.agent.context import ContextManager
from codeflow.agent.tool_execution import (
    aggregate_tool_call_chunks,
    run_tool_batch,
    run_tool,
)
from codeflow import debug


# ── Subagent type definitions (Codex-style) ──────────────────────────

EXPLORE_TOOLS = ["Glob", "Grep", "Read", "LS", "Bash"]

PLAN_TOOLS = ["Glob", "Grep", "Read", "LS"]

GENERAL_PURPOSE_SYSTEM_PROMPT = (
    "You are a focused coding assistant running as an isolated subagent with a STRICT time budget. "
    "Complete the assigned task with MINIMAL tool calls (aim for 1-2). "
    "Stop IMMEDIATELY once you have enough information to answer — do NOT explore further. "
    "Your task is SPECIFIC and NARROW; do NOT expand it. "
    "Return a clear, concise summary. Limit your response to the essential facts."
)

EXPLORE_SYSTEM_PROMPT = (
    "You are a fast agent specialized for exploring codebases with a STRICT time budget. "
    "Use the FEWEST possible tool calls to find what is needed (aim for 1-2). "
    "STOP IMMEDIATELY once you have the answer. "
    "Do NOT write or modify any files. "
    "Do NOT read entire files when a Grep or Glob suffices. "
    "Do NOT explore beyond the specific task assigned to you. "
    "Report back concisely in a few sentences."
)

PLAN_SYSTEM_PROMPT = (
    "You are a software architect agent for designing implementation plans. "
    "Analyze the codebase and design clear implementation steps with MINIMAL tool calls (aim for 1-2). "
    "STOP IMMEDIATELY once you have enough context. "
    "Do NOT write or modify any files. "
    "Do NOT read files that are not directly relevant. "
    "Do NOT explore beyond the specific architecture question asked. "
    "Return a structured, concise implementation plan."
)

SUBAGENT_TYPES: dict[str, dict[str, Any]] = {
    "general-purpose": {
        "system_prompt": GENERAL_PURPOSE_SYSTEM_PROMPT,
        "tools": None,
        "allow_writes": True,
    },
    "explore": {
        "system_prompt": EXPLORE_SYSTEM_PROMPT,
        "tools": EXPLORE_TOOLS,
        "allow_writes": False,
    },
    "plan": {
        "system_prompt": PLAN_SYSTEM_PROMPT,
        "tools": PLAN_TOOLS,
        "allow_writes": False,
    },
}


# ── Data classes ──────────────────────────────────────────────────────

@dataclass
class SubAgentConfig:
    """Configuration for a subagent"""
    system_prompt: str
    tools: Optional[list[str]] = None  # None = all tools
    max_turns: int = 3
    timeout: int = 60
    description: str = ""
    subagent_type: str = "general-purpose"


@dataclass
class SubAgentTask:
    """A task for a subagent"""
    id: str
    input: str
    config: SubAgentConfig


@dataclass
class SubAgentResult:
    """Result from a subagent"""
    task_id: str
    content: str
    success: bool
    error: Optional[str] = None
    description: str = ""
    subagent_type: str = "general-purpose"
    tool_calls_count: int = 0
    turns_used: int = 0
    files_read: list[str] = field(default_factory=list)
    files_changed: list[str] = field(default_factory=list)


@dataclass
class SubAgentEvent:
    """Real-time event from a running subagent"""
    task_id: str
    event_type: str  # "started", "turn", "tool_start", "tool_end", "streaming", "completed", "error", "timeout"
    data: dict = field(default_factory=dict)
    description: str = ""
    subagent_type: str = "general-purpose"


# ── SubAgent ──────────────────────────────────────────────────────────

class SubAgent:
    """A child agent for delegated tasks"""
    
    def __init__(
        self,
        task_id: str,
        model_client: OpenAIClient,
        tool_registry: ToolRegistry,
        config: SubAgentConfig,
        on_progress: Optional[Callable[[str, str], None]] = None,
        on_stream: Optional[Callable[[str], None]] = None,
        on_tool_start: Optional[Callable[[str, dict, str], None]] = None,
        on_tool_end: Optional[Callable[[str, str, float, str], None]] = None,
        on_event: Optional[Callable[[SubAgentEvent], None]] = None,
        context: Optional[ContextManager] = None,
    ):
        self.task_id = task_id
        self.model_client = model_client
        self.tool_registry = tool_registry
        self.config = config
        self.on_progress = on_progress
        self.on_stream = on_stream
        self.on_tool_start = on_tool_start
        self.on_tool_end = on_tool_end
        self.on_event = on_event
        self.context = context or ContextManager()
        self.context.system_layer.set_prompt(config.system_prompt)
        self._status = "pending"
        self._cancelled = False
        self._tool_calls_count = 0
        self._turns_used = 0
        self._files_read: list[str] = []
        self._files_changed: list[str] = []

    @property
    def status(self) -> str:
        return self._status
    
    def cancel(self):
        """Cancel the subagent execution."""
        self._cancelled = True
        self._status = "cancelled"
        self._emit_event("cancelled")

    def _emit_event(self, event_type: str, data: dict | None = None):
        """Emit a real-time event to the UI layer."""
        if self.on_event is None:
            return
        event = SubAgentEvent(
            task_id=self.task_id,
            event_type=event_type,
            data=data or {},
            description=self.config.description,
            subagent_type=self.config.subagent_type,
        )
        try:
            self.on_event(event)
        except Exception as exc:
            debug.log_error(exc, "SubAgent on_event callback error")

    def create_bridge_summary(self) -> str:
        """Create a compact summary of subagent work for parent context.

        This is designed to be as small as possible while preserving the
        key information the parent agent needs.  The parent's context
        window is precious, and a verbose bridge summary would waste it.

        Format: one line per key fact, no prose.
        """
        messages = self.context.conversation_layer.messages
        if not messages:
            return f"SubAgent [{self.task_id}]: no activity"

        tool_counts: dict[str, int] = {}
        files_changed: list[str] = []
        final_answer = ""

        for msg in messages:
            if msg.role == "assistant" and msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_counts[tc.name] = tool_counts.get(tc.name, 0) + 1
            if msg.role == "assistant" and msg.content and not msg.tool_calls:
                final_answer = msg.content

        for (cat, key), value in self.context.session_facts.items():
            if cat == "file" and "changed" in value:
                files_changed.append(key)

        parts = [f"SubAgent [{self.task_id}]:"]
        if self.config.description:
            parts[0] = f"SubAgent [{self.task_id}] '{self.config.description}':"
        if tool_counts:
            tool_summary = ", ".join(
                f"{name}" + (f"×{count}" if count > 1 else "")
                for name, count in sorted(tool_counts.items())
            )
            parts.append(f"tools: {tool_summary}")
        if files_changed:
            unique_files = sorted(set(files_changed))
            parts.append(f"files: {', '.join(unique_files)}")
        if final_answer:
            truncated = final_answer[:300]
            if len(final_answer) > 300:
                truncated += "..."
            parts.append(f"result: {truncated}")

        return "\n".join(parts)
    
    def _get_tools(self) -> Optional[list[dict]]:
        """Get tools for this subagent"""
        if self.config.tools is None:
            return self.tool_registry.to_openai_tools()
        
        filtered_tools = []
        for name in self.config.tools:
            tool = self.tool_registry.get(name)
            if tool:
                filtered_tools.append(tool.to_openai_spec())
        return filtered_tools if filtered_tools else None
    
    async def run(self, input_text: str) -> SubAgentResult:
        """Execute the subagent task"""
        self._status = "running"
        self._emit_event("started", {"max_turns": self.config.max_turns})
        if self.on_progress:
            self.on_progress(self.task_id, "started")

        try:
            return await asyncio.wait_for(self._run_internal(input_text), timeout=self.config.timeout)
        except asyncio.TimeoutError:
            self._status = "timeout"
            self._emit_event("timeout", {"timeout": self.config.timeout})
            return SubAgentResult(
                task_id=self.task_id,
                content="",
                success=False,
                error="Timeout",
                description=self.config.description,
                subagent_type=self.config.subagent_type,
                tool_calls_count=self._tool_calls_count,
                turns_used=self._turns_used,
                files_read=list(self._files_read),
                files_changed=list(self._files_changed),
            )
        except Exception as e:
            self._status = "error"
            self._emit_event("error", {"error": str(e)})
            return SubAgentResult(
                task_id=self.task_id,
                content="",
                success=False,
                error=str(e),
                description=self.config.description,
                subagent_type=self.config.subagent_type,
                tool_calls_count=self._tool_calls_count,
                turns_used=self._turns_used,
                files_read=list(self._files_read),
                files_changed=list(self._files_changed),
            )

    async def _run_internal(self, input_text: str) -> SubAgentResult:
        self.context.add_message("user", input_text)

        for turn in range(self.config.max_turns):
            if self._cancelled:
                self._status = "cancelled"
                return SubAgentResult(
                    task_id=self.task_id,
                    content="",
                    success=False,
                    error="Cancelled",
                    description=self.config.description,
                    subagent_type=self.config.subagent_type,
                    tool_calls_count=self._tool_calls_count,
                    turns_used=self._turns_used,
                    files_read=list(self._files_read),
                    files_changed=list(self._files_changed),
                )

            self._turns_used = turn + 1
            self._emit_event("turn", {"turn": turn + 1})

            try:
                if self.context.should_compress():
                    await self.context.auto_compress(self.model_client)
            except Exception as exc:
                debug.log_error(exc, "SubAgent auto-compress failed")

            messages = self.context.build_messages()
            tools = self._get_tools()

            chunk_tool_calls_collected: list[dict] = []
            full_content = ""
            full_reasoning = ""
            is_tool_turn = False

            async for chunk in self.model_client.stream(messages, tools=tools):
                if self._cancelled:
                    self._status = "cancelled"
                    return SubAgentResult(
                        task_id=self.task_id,
                        content=full_content,
                        success=False,
                        error="Cancelled",
                        description=self.config.description,
                        subagent_type=self.config.subagent_type,
                        tool_calls_count=self._tool_calls_count,
                        turns_used=self._turns_used,
                        files_read=list(self._files_read),
                        files_changed=list(self._files_changed),
                    )

                if chunk.reasoning_content:
                    full_reasoning += chunk.reasoning_content

                if chunk.content:
                    full_content += chunk.content
                    self._emit_event("streaming", {"content": chunk.content})
                    if self.on_stream:
                        self.on_stream(chunk.content)

                chunk_tool_calls = chunk.tool_calls or ([chunk.tool_call] if chunk.tool_call else [])
                if chunk_tool_calls:
                    is_tool_turn = True
                    chunk_tool_calls_collected.extend(chunk_tool_calls)

                if chunk.finish_reason == "tool_calls":
                    is_tool_turn = True

            # Check cancellation after stream loop finishes (e.g. when the
            # generator returned without yielding any chunks because it was
            # sleeping when cancel() was called).
            if self._cancelled:
                self._status = "cancelled"
                return SubAgentResult(
                    task_id=self.task_id,
                    content=full_content,
                    success=False,
                    error="Cancelled",
                    description=self.config.description,
                    subagent_type=self.config.subagent_type,
                    tool_calls_count=self._tool_calls_count,
                    turns_used=self._turns_used,
                    files_read=list(self._files_read),
                    files_changed=list(self._files_changed),
                )

            ordered_tool_calls = aggregate_tool_call_chunks(chunk_tool_calls_collected)

            if is_tool_turn and ordered_tool_calls:
                from codeflow.agent.context import ToolCall

                tool_call_objs = [
                    ToolCall(
                        id=tc["id"],
                        type="function",
                        name=tc["name"],
                        arguments=tc["arguments"],
                    )
                    for tc in ordered_tool_calls
                ]
                self.context.add_message(role="assistant", content=full_content or None, tool_calls=tool_call_objs, reasoning_content=full_reasoning or None)

                allowed = (
                    set(self.config.tools)
                    if self.config.tools is not None
                    else None
                )

                self._tool_calls_count += len(ordered_tool_calls)

                results = await self._execute_tool_batch(
                    ordered_tool_calls,
                    allowed_tools=allowed,
                )
                for tc, result in zip(ordered_tool_calls, results):
                    self._track_tool_fact(tc, result)
                    self.context.add_message(role="tool", content=result, tool_call_id=tc["id"])
                continue

            if full_content:
                self.context.add_message(
                    "assistant",
                    full_content,
                    reasoning_content=full_reasoning or None,
                )

            self._status = "completed"
            self._emit_event("completed", {"content_length": len(full_content)})
            return SubAgentResult(
                task_id=self.task_id,
                content=full_content,
                success=True,
                description=self.config.description,
                subagent_type=self.config.subagent_type,
                tool_calls_count=self._tool_calls_count,
                turns_used=self._turns_used,
                files_read=list(self._files_read),
                files_changed=list(self._files_changed),
            )

        self._status = "max_turns_reached"
        self._emit_event("error", {"error": "Max turns reached"})
        return SubAgentResult(
            task_id=self.task_id,
            content="",
            success=False,
            error="Max turns reached",
            description=self.config.description,
            subagent_type=self.config.subagent_type,
            tool_calls_count=self._tool_calls_count,
            turns_used=self._turns_used,
            files_read=list(self._files_read),
            files_changed=list(self._files_changed),
        )

    def _track_tool_fact(self, tool_call: dict, result: str) -> None:
        """Track which files were read/changed by this subagent."""
        from codeflow.agent.tool_execution import parse_tool_arguments
        name = tool_call.get("name") or ""
        args, _ = parse_tool_arguments(name, tool_call.get("arguments"))
        if not isinstance(args, dict):
            return

        file_path = args.get("file_path") or args.get("path") or args.get("pattern")
        if name in ("Read", "Glob", "Grep", "LS") and file_path:
            self._files_read.append(str(file_path))
        elif name in ("Write", "Edit", "MultiEdit", "PatchApply", "RevertOwnChanges") and file_path:
            self._files_changed.append(str(file_path))
    
    async def _execute_tool(
        self,
        tool_call: dict,
        allowed_tools: Optional[set[str]] = None,
    ) -> str:
        """Execute a tool call via the shared helper (kept for back-compat)."""
        name = tool_call.get("name") or ""
        args_str = tool_call.get("arguments", "{}")
        call_id = tool_call.get("id") or ""

        from codeflow.agent.tool_execution import parse_tool_arguments
        args, _ = parse_tool_arguments(name, args_str)

        self._emit_event("tool_start", {
            "name": name,
            "call_id": call_id,
            "target": self._extract_target(args) if isinstance(args, dict) else "",
        })

        if allowed_tools is None and self.config.tools is not None:
            allowed_tools = set(self.config.tools)
        result = await run_tool(
            tool_call=tool_call,
            tool_registry=self.tool_registry,
            allowed_tools=allowed_tools,
            on_tool_start=self.on_tool_start,
            on_tool_end=self.on_tool_end,
            default_timeout_ms=300_000,
        )

        is_error = result.lower().startswith("error")
        self._emit_event("tool_end", {
            "name": name,
            "call_id": call_id,
            "is_error": is_error,
            "result_length": len(result),
        })

        return result

    @staticmethod
    def _extract_target(args: dict) -> str:
        for key in ("file_path", "path", "command", "pattern", "query", "url", "glob"):
            if key in args and args[key] not in (None, ""):
                return str(args[key])[:80]
        return ""

    async def _execute_tool_batch(
        self,
        tool_calls: list[dict],
        allowed_tools: Optional[set[str]] = None,
    ) -> list[str]:
        """Execute tool calls with the shared Agent/SubAgent policy."""

        async def execute_with_progress(tool_call: dict) -> str:
            if self.on_progress:
                self.on_progress(self.task_id, f"tool: {tool_call['name']}")
            return await self._execute_tool(
                tool_call,
                allowed_tools=allowed_tools,
            )

        return await run_tool_batch(
            tool_calls=tool_calls,
            tool_registry=self.tool_registry,
            execute_tool=execute_with_progress,
        )


# ── SubAgentManager ───────────────────────────────────────────────────

class SubAgentManager:
    """Manages multiple subagents for parallel execution"""
    
    def __init__(
        self,
        model_client: OpenAIClient,
        tool_registry: ToolRegistry,
        max_concurrent: int = 3,
        on_progress: Optional[Callable[[str, str], None]] = None,
        on_stream: Optional[Callable[[str], None]] = None,
        on_tool_start: Optional[Callable[[str, dict, str], None]] = None,
        on_tool_end: Optional[Callable[[str, str, float, str], None]] = None,
        on_event: Optional[Callable[[SubAgentEvent], None]] = None,
    ):
        self.model_client = model_client
        self.tool_registry = tool_registry
        self.max_concurrent = max_concurrent
        self.on_progress = on_progress
        self.on_stream = on_stream
        self.on_tool_start = on_tool_start
        self.on_tool_end = on_tool_end
        self.on_event = on_event
        self.subagents: dict[str, SubAgent] = {}
        self._completed_statuses: dict[str, str] = {}
    
    def spawn(self, task: SubAgentTask) -> SubAgent:
        """Create a subagent for a task"""
        subagent = SubAgent(
            task_id=task.id,
            model_client=self.model_client,
            tool_registry=self.tool_registry,
            config=task.config,
            on_progress=self.on_progress,
            on_stream=self.on_stream,
            on_tool_start=self.on_tool_start,
            on_tool_end=self.on_tool_end,
            on_event=self.on_event,
        )
        self.subagents[task.id] = subagent
        return subagent
    
    async def run_single(self, task: SubAgentTask) -> SubAgentResult:
        """Run a single task"""
        subagent = self.spawn(task)
        result = await subagent.run(task.input)
        self._completed_statuses[task.id] = subagent.status
        self.subagents.pop(task.id, None)
        return result
    
    async def run_parallel(self, tasks: list[SubAgentTask]) -> list[SubAgentResult]:
        """Run multiple tasks in parallel with concurrency limit"""
        semaphore = asyncio.Semaphore(self.max_concurrent)
        
        async def run_with_limit(task: SubAgentTask) -> SubAgentResult:
            async with semaphore:
                return await self.run_single(task)
        
        results = await asyncio.gather(*[run_with_limit(t) for t in tasks])
        return list(results)
    
    def get_status(self) -> dict[str, str]:
        """Get status of all subagents"""
        return {
            **self._completed_statuses,
            **{task_id: sa.status for task_id, sa in self.subagents.items()},
        }

    def cancel_all(self):
        """Cancel all running subagents."""
        for subagent in self.subagents.values():
            subagent.cancel()

    def get_active_subagents(self) -> dict[str, SubAgent]:
        """Get currently running subagents."""
        return {tid: sa for tid, sa in self.subagents.items() if sa.status == "running"}
