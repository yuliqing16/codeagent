"""SubAgent system for parallel task execution"""

import asyncio
from dataclasses import dataclass, field
from typing import Optional, Callable, Any
from codeflow.model.client import OpenAIClient, StreamChunk
from codeflow.tools.registry import ToolRegistry
from codeflow.agent.context import ContextManager
from codeflow.agent.tool_execution import aggregate_tool_call_chunks, parse_tool_arguments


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
    ):
        self.task_id = task_id
        self.model_client = model_client
        self.tool_registry = tool_registry
        self.config = config
        self.on_progress = on_progress
        self.on_stream = on_stream
        self.on_tool_start = on_tool_start
        self.on_tool_end = on_tool_end
        self.context = ContextManager()
        self.context.system_layer.set_prompt(config.system_prompt)
        self._status = "pending"

    @property
    def status(self) -> str:
        return self._status
    
    def create_bridge_summary(self) -> str:
        """Create a summary of subagent work for parent context."""
        messages = self.context.conversation_layer.messages
        if not messages:
            return ""
        
        parts = [f"SubAgent [{self.task_id}] completed:"]
        
        tool_calls = []
        for msg in messages:
            if msg.role == "assistant" and msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_calls.append(tc.name)
        
        if tool_calls:
            parts.append(f"Tools used: {', '.join(set(tool_calls))}")
        
        for msg in reversed(messages):
            if msg.role == "assistant" and not msg.tool_calls and msg.content:
                parts.append(f"Result: {msg.content[:200]}")
                break
        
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
            messages = self.context.build_messages()
            tools = self._get_tools()

            chunk_tool_calls_collected: list[dict] = []
            full_content = ""
            is_tool_turn = False

            async for chunk in self.model_client.stream(messages, tools=tools):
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
                self.context.add_message(role="assistant", content=full_content or None, tool_calls=tool_call_objs)

                for tc in ordered_tool_calls:
                    if self.on_progress:
                        self.on_progress(self.task_id, f"tool: {tc['name']}")

                    result = await self._execute_tool(tc)
                    self.context.add_message(role="tool", content=result, tool_call_id=tc["id"])
                continue

            if full_content:
                self.context.add_message("assistant", full_content)

            self._status = "completed"
            return SubAgentResult(task_id=self.task_id, content=full_content, success=True)

        self._status = "max_turns_reached"
        return SubAgentResult(task_id=self.task_id, content="", success=False, error="Max turns reached")
    
    async def _execute_tool(self, tool_call: dict) -> str:
        """Execute a tool call"""
        import json
        import time
        from codeflow import debug
        
        name = tool_call.get("name")
        args_str = tool_call.get("arguments", "{}")
        call_id = tool_call.get("id", f"{name}-{time.time()}")

        if self.config.tools is not None and name not in set(self.config.tools):
            return f"Error: Tool '{name}' is not allowed for this subagent"
         
        args, parse_error = parse_tool_arguments(name, args_str)
        if parse_error:
            debug.log_error(ValueError(parse_error), f"Failed to parse tool arguments for {name}")
            return parse_error

        if not isinstance(args, dict):
            return f"Error: Tool arguments must be a JSON object, got {type(args).__name__}"

        tool = self.tool_registry.get(name)
        if not tool:
            return f"Error: Unknown tool: {name}"
        
        # Call on_tool_start callback
        if self.on_tool_start:
            try:
                self.on_tool_start(name, args, call_id)
            except Exception as e:
                debug.log_error(e, f"Error in on_tool_start callback for {name}")
        
        # Measure execution time
        start_time = time.perf_counter()
        try:
            result = await tool.execute(**args)
            if result is None:
                result = ""
        except Exception as e:
            debug.log_error(e, f"Error executing tool {name}")
            result = f"Error: {type(e).__name__}: {str(e)}"
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        
        # Call on_tool_end callback
        if self.on_tool_end:
            try:
                self.on_tool_end(name, result, elapsed_ms, call_id)
            except Exception as e:
                debug.log_error(e, f"Error in on_tool_end callback for {name}")
        
        return result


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
