"""Agent core - main orchestration logic"""

import json
import time
from typing import AsyncIterator, Optional, Callable
from codeflow.agent.context import ContextManager
from codeflow.model.client import OpenAIClient, StreamChunk
from codeflow.tools.registry import ToolRegistry
from codeflow.skills.base import Skill
from codeflow.skills.loader import SkillLoader
from codeflow.agent.subagent import SubAgent, SubAgentConfig
from codeflow import debug


class Agent:
    """Main agent orchestrating LLM, tools, and context"""
    
    def __init__(
        self,
        model_client: OpenAIClient,
        context: Optional[ContextManager] = None,
        tools: Optional[ToolRegistry] = None,
        on_stream: Optional[Callable[[str], None]] = None,
        on_tool_call: Optional[Callable[[str, dict], None]] = None,
        on_tool_start: Optional[Callable[[str, dict, str], None]] = None,
        on_tool_end: Optional[Callable[[str, str, float, str], None]] = None,
        skills: Optional[SkillLoader] = None,
        on_subagent: Optional[Callable[[str, str], None]] = None,
    ):
        self.model_client = model_client
        self.context = context or ContextManager()
        self.tools = tools or ToolRegistry()
        self.on_stream = on_stream
        self.on_tool_call = on_tool_call
        self.on_tool_start = on_tool_start
        self.on_tool_end = on_tool_end
        self.skills = skills or SkillLoader()
        self.skills.load_all()
        self.on_subagent = on_subagent
        
        # Register skill tools
        from codeflow.tools.skills import ActivateSkillTool, SkillTool
        self.tools.register(ActivateSkillTool(self))
        self.tools.register(SkillTool(self))
    
    async def process(self, user_input: str) -> AsyncIterator[StreamChunk]:
        """Process a user message and yield response chunks"""
        # Log user input
        debug.log_user_input(user_input)
        
        self.context.add_message("user", user_input)
        
        while True:
            messages = self.context.build_messages()
            tool_specs = self.tools.to_openai_tools() if self.tools.list_names() else None
            
            # Log model request
            debug.log_model_request(
                messages=messages,
                model=self.model_client.current_model,
                tools=tool_specs
            )
            
            current_tool_call = None
            tool_call_buffer = ""
            last_chunk = None
            full_content = ""
            full_reasoning = ""
            
            async for chunk in self.model_client.stream(messages, tools=tool_specs):
                last_chunk = chunk
                
                # Stream reasoning content (thinking)
                if chunk.reasoning_content:
                    full_reasoning += chunk.reasoning_content
                    yield chunk
                
                # Stream content
                if chunk.content:
                    full_content += chunk.content
                    if self.on_stream:
                        self.on_stream(chunk.content)
                    yield chunk
                
                # Handle tool calls
                if chunk.tool_call:
                    if chunk.tool_call.get("id"):
                        # New tool call
                        current_tool_call = chunk.tool_call
                        tool_call_buffer = chunk.tool_call.get("arguments", "")
                    elif current_tool_call:
                        # Continuation of tool call
                        tool_call_buffer += chunk.tool_call.get("arguments", "")
                
                if chunk.finish_reason == "tool_calls" and current_tool_call:
                    # Execute tool
                    current_tool_call["arguments"] = tool_call_buffer
                    call_id = current_tool_call.get("id", f"call_{time.time()}")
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
                        content=full_content or None,
                        tool_calls=[tool_call_obj]
                    )
                    
                    # Add tool result message with tool_call_id
                    self.context.add_message(
                        role="tool",
                        content=result,
                        tool_call_id=call_id
                    )
                    break
            else:
                # No tool call, we're done
                if full_content:
                    # Log model response
                    debug.log_model_response(full_content, full_reasoning)
                    self.context.add_message("assistant", full_content)
                break
    
    async def _execute_tool(self, tool_call: dict) -> str:
        """Execute a tool call and return result"""
        name = tool_call.get("name")
        args_str = tool_call.get("arguments", "{}")
        call_id = tool_call.get("id", f"{name}-{time.time()}")
        
        try:
            args = json.loads(args_str) if args_str else {}
        except json.JSONDecodeError:
            return f"Error: Invalid JSON arguments: {args_str}"
        
        tool = self.tools.get(name)
        if not tool:
            return f"Error: Unknown tool: {name}"
        
        # Log tool call
        debug.log_tool_call(name, args, call_id)
        
        # Call on_tool_start callback
        if self.on_tool_start:
            self.on_tool_start(name, args, call_id)
        
        # Keep legacy callback for backward compatibility
        if self.on_tool_call:
            self.on_tool_call(name, args)
        
        # Measure execution time
        start_time = time.perf_counter()
        result = await tool.execute(**args)
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        
        # Log tool result
        debug.log_tool_result(name, result, elapsed_ms, call_id)
        
        # Call on_tool_end callback
        if self.on_tool_end:
            self.on_tool_end(name, result, elapsed_ms, call_id)
        
        return result
    
    async def run_task(self, user_input: str) -> str:
        """Run a task and return final response"""
        full_response = []
        async for chunk in self.process(user_input):
            if chunk.content:
                full_response.append(chunk.content)
        return "".join(full_response)
    
    async def execute_skill(self, skill_name: str, input_text: str) -> str:
        """Execute a skill, optionally as a subagent"""
        skill = self.skills.get(skill_name)
        if not skill:
            return f"Error: Skill '{skill_name}' not found"
        
        if skill.config.as_subagent:
            # Run as subagent
            config = SubAgentConfig(
                system_prompt=skill.get_system_prompt(input=input_text),
                tools=skill.config.allowed_tools if skill.config.allowed_tools else None,
                max_turns=skill.config.max_turns,
                timeout=skill.config.timeout,
            )
            
            subagent = SubAgent(
                task_id=f"skill-{skill_name}",
                model_client=self.model_client,
                tool_registry=self.tools,
                config=config,
                on_progress=self.on_subagent,
            )
            
            result = await subagent.run(input_text)
            return result.content if result.success else f"Error: {result.error}"
        else:
            # Inject prompt directly
            self.context.add_message("system", skill.get_system_prompt(input=input_text))
            return "Skill prompt injected into context"
    
    def list_skills(self) -> list[str]:
        """List available skills"""
        return self.skills.list_names()
