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


@dataclass
class SubAgentConfig:
    """Configuration for a subagent"""
    system_prompt: str
    tools: Optional[list[str]] = None  # None = all tools
    max_turns: int = 10
    timeout: int = 300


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
        self.context = context or ContextManager()
        self.context.system_layer.set_prompt(config.system_prompt)
        self._status = "pending"

    @property
    def status(self) -> str:
        return self._status
    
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

        # Collect tool usage stats
        tool_counts: dict[str, int] = {}
        files_changed: list[str] = []
        final_answer = ""

        for msg in messages:
            if msg.role == "assistant" and msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_counts[tc.name] = tool_counts.get(tc.name, 0) + 1
            # Track file changes from facts
            if msg.role == "assistant" and msg.content and not msg.tool_calls:
                final_answer = msg.content

        # Read session facts for file changes (more reliable than parsing)
        for (cat, key), value in self.context.session_facts.items():
            if cat == "file" and "changed" in value:
                files_changed.append(key)

        parts = [f"SubAgent [{self.task_id}]:"]
        if tool_counts:
            tool_summary = ", ".join(
                f"{name}" + (f"×{count}" if count > 1 else "")
                for name, count in sorted(tool_counts.items())
            )
            parts.append(f"tools: {tool_summary}")
        if files_changed:
            # Deduplicate and sort
            unique_files = sorted(set(files_changed))
            parts.append(f"files: {', '.join(unique_files)}")
        if final_answer:
            # Truncate to 300 chars to keep bridge compact
            truncated = final_answer[:300]
            if len(final_answer) > 300:
                truncated += "..."
            parts.append(f"result: {truncated}")

        return "\n".join(parts)
    
    def _get_tools(self) -> Optional[list[dict]]:
        """Get tools for this subagent"""
        if self.config.tools is None:
            return self.tool_registry.to_openai_tools()
        
        # Filter tools by allowed names
        filtered_tools = []
        for name in self.config.tools:
            tool = self.tool_registry.get(name)
            if tool:
                filtered_tools.append(tool.to_openai_spec())
        return filtered_tools if filtered_tools else None
    
    async def run(self, input_text: str) -> SubAgentResult:
        """Execute the subagent task"""
        self._status = "running"
        if self.on_progress:
            self.on_progress(self.task_id, "started")

        try:
            return await asyncio.wait_for(self._run_internal(input_text), timeout=self.config.timeout)
        except asyncio.TimeoutError:
            self._status = "timeout"
            return SubAgentResult(
                task_id=self.task_id,
                content="",
                success=False,
                error="Timeout"
            )
        except Exception as e:
            self._status = "error"
            return SubAgentResult(
                task_id=self.task_id,
                content="",
                success=False,
                error=str(e)
            )

    async def _run_internal(self, input_text: str) -> SubAgentResult:
        self.context.add_message("user", input_text)

        for _turn in range(self.config.max_turns):
            # Auto-compress so long subagent runs don't blow the context window.
            try:
                if self.context.should_compress():
                    await self.context.auto_compress(self.model_client)
            except Exception as exc:  # pragma: no cover
                from codeflow import debug
                debug.log_error(exc, "SubAgent auto-compress failed")

            messages = self.context.build_messages()
            tools = self._get_tools()

            chunk_tool_calls_collected: list[dict] = []
            full_content = ""
            full_reasoning = ""
            is_tool_turn = False

            async for chunk in self.model_client.stream(messages, tools=tools):
                if chunk.reasoning_content:
                    full_reasoning += chunk.reasoning_content

                if chunk.content:
                    full_content += chunk.content
                    if self.on_stream:
                        self.on_stream(chunk.content)

                chunk_tool_calls = chunk.tool_calls or ([chunk.tool_call] if chunk.tool_call else [])
                if chunk_tool_calls:
                    is_tool_turn = True
                    chunk_tool_calls_collected.extend(chunk_tool_calls)

                if chunk.finish_reason == "tool_calls":
                    is_tool_turn = True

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

                results = await self._execute_tool_batch(
                    ordered_tool_calls,
                    allowed_tools=allowed,
                )
                for tc, result in zip(ordered_tool_calls, results):
                    self.context.add_message(role="tool", content=result, tool_call_id=tc["id"])
                continue

            if full_content:
                self.context.add_message(
                    "assistant",
                    full_content,
                    reasoning_content=full_reasoning or None,
                )

            self._status = "completed"
            return SubAgentResult(task_id=self.task_id, content=full_content, success=True)

        self._status = "max_turns_reached"
        return SubAgentResult(task_id=self.task_id, content="", success=False, error="Max turns reached")
    
    async def _execute_tool(
        self,
        tool_call: dict,
        allowed_tools: Optional[set[str]] = None,
    ) -> str:
        """Execute a tool call via the shared helper (kept for back-compat)."""
        if allowed_tools is None and self.config.tools is not None:
            allowed_tools = set(self.config.tools)
        return await run_tool(
            tool_call=tool_call,
            tool_registry=self.tool_registry,
            allowed_tools=allowed_tools,
            on_tool_start=self.on_tool_start,
            on_tool_end=self.on_tool_end,
            default_timeout_ms=300_000,
        )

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
    ):
        self.model_client = model_client
        self.tool_registry = tool_registry
        self.max_concurrent = max_concurrent
        self.on_progress = on_progress
        self.on_stream = on_stream
        self.on_tool_start = on_tool_start
        self.on_tool_end = on_tool_end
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
