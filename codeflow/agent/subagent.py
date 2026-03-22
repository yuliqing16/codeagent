"""SubAgent system for parallel task execution"""

import asyncio
from dataclasses import dataclass, field
from typing import Optional, Callable, Any
from codeflow.model.client import OpenAIClient, StreamChunk
from codeflow.tools.registry import ToolRegistry
from codeflow.agent.context import ContextManager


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
    ):
        self.task_id = task_id
        self.model_client = model_client
        self.tool_registry = tool_registry
        self.config = config
        self.on_progress = on_progress
        self.context = ContextManager()
        self.context.SYSTEM_PROMPT = config.system_prompt
        self._status = "pending"
    
    @property
    def status(self) -> str:
        return self._status
    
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
        import json
        
        self._status = "running"
        if self.on_progress:
            self.on_progress(self.task_id, "started")
        
        try:
            self.context.add_message("user", input_text)
            
            for turn in range(self.config.max_turns):
                messages = self.context.build_messages()
                tools = self._get_tools()
                
                current_tool_call = None
                tool_call_buffer = ""
                last_content = ""
                
                async for chunk in self.model_client.stream(messages, tools=tools):
                    if chunk.content:
                        last_content += chunk.content
                    
                    if chunk.tool_call:
                        if chunk.tool_call.get("id"):
                            current_tool_call = chunk.tool_call
                            tool_call_buffer = chunk.tool_call.get("arguments", "")
                        elif current_tool_call:
                            tool_call_buffer += chunk.tool_call.get("arguments", "")
                    
                    if chunk.finish_reason == "tool_calls" and current_tool_call:
                        # Execute tool
                        current_tool_call["arguments"] = tool_call_buffer
                        call_id = current_tool_call.get("id", f"call_{self.task_id}")
                        result = await self._execute_tool(current_tool_call)
                        
                        # Add assistant message with tool_calls
                        from codeflow.agent.context import ToolCall
                        tool_call_obj = ToolCall(
                            id=call_id,
                            type="function",
                            name=current_tool_call.get("name", ""),
                            arguments=current_tool_call.get("arguments", "{}")
                        )
                        self.context.add_message(
                            role="assistant",
                            content=last_content or None,
                            tool_calls=[tool_call_obj]
                        )
                        
                        # Add tool result message with tool_call_id
                        self.context.add_message(
                            role="tool",
                            content=result,
                            tool_call_id=call_id
                        )
                        
                        if self.on_progress:
                            self.on_progress(self.task_id, f"tool: {current_tool_call['name']}")
                        break
                else:
                    # No tool call, we're done
                    self._status = "completed"
                    return SubAgentResult(
                        task_id=self.task_id,
                        content=last_content,
                        success=True
                    )
            
            # Max turns reached
            self._status = "timeout"
            return SubAgentResult(
                task_id=self.task_id,
                content="",
                success=False,
                error="Max turns reached"
            )
        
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
    
    async def _execute_tool(self, tool_call: dict) -> str:
        """Execute a tool call"""
        import json
        
        name = tool_call.get("name")
        args_str = tool_call.get("arguments", "{}")
        
        try:
            args = json.loads(args_str) if args_str else {}
        except json.JSONDecodeError:
            return f"Error: Invalid JSON arguments"
        
        tool = self.tool_registry.get(name)
        if not tool:
            return f"Error: Unknown tool: {name}"
        
        return await tool.execute(**args)


class SubAgentManager:
    """Manages multiple subagents for parallel execution"""
    
    def __init__(
        self,
        model_client: OpenAIClient,
        tool_registry: ToolRegistry,
        max_concurrent: int = 3,
        on_progress: Optional[Callable[[str, str], None]] = None,
    ):
        self.model_client = model_client
        self.tool_registry = tool_registry
        self.max_concurrent = max_concurrent
        self.on_progress = on_progress
        self.subagents: dict[str, SubAgent] = {}
    
    def spawn(self, task: SubAgentTask) -> SubAgent:
        """Create a subagent for a task"""
        subagent = SubAgent(
            task_id=task.id,
            model_client=self.model_client,
            tool_registry=self.tool_registry,
            config=task.config,
            on_progress=self.on_progress,
        )
        self.subagents[task.id] = subagent
        return subagent
    
    async def run_single(self, task: SubAgentTask) -> SubAgentResult:
        """Run a single task"""
        subagent = self.spawn(task)
        return await subagent.run(task.input)
    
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
        return {task_id: sa.status for task_id, sa in self.subagents.items()}
