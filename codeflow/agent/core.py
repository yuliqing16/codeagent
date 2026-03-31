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
from codeflow.collaboration import (
    CollaborationMode,
    get_mode_allowed_tools,
    get_mode_system_prompts,
)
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
        self._auto_compress = True
        self._cancelled = False
        
        # Update available skills in context
        skill_list = []
        for name, skill in self.skills.skills.items():
            skill_list.append(f"- **{name}**: {skill.description}")
        
        self.context.system_layer.update_vars({
            "AVAILABLE_SKILLS": "\n".join(skill_list)
        })
        
        # Register skill tools
        from codeflow.tools.skills import ActivateSkillTool, SkillTool
        self.tools.register(ActivateSkillTool(self))
        self.tools.register(SkillTool(self))
    
    def cancel(self):
        """Cancel the current operation"""
        self._cancelled = True
    
    def reset_cancel(self):
        """Reset cancellation state for new request"""
        self._cancelled = False
    
    async def process(
        self,
        user_input: str,
        collaboration_mode: Optional[CollaborationMode] = None,
        system_prompts: Optional[list[str]] = None,
        allowed_tools: Optional[set[str]] = None,
    ) -> AsyncIterator[StreamChunk]:
        """Process a user message with optional per-request overlays."""
        self._cancelled = False
        
        # Log user input
        debug.log_user_input(user_input)
        
        self.context.add_message("user", user_input)

        extra_system_prompts = list(system_prompts or [])
        allowed_tool_names = None if allowed_tools is None else set(allowed_tools)

        if collaboration_mode is not None:
            extra_system_prompts = [
                *get_mode_system_prompts(collaboration_mode),
                *extra_system_prompts,
            ]
            mode_allowed_tools = get_mode_allowed_tools(
                collaboration_mode,
                self.tools.list_names(),
            )
            if mode_allowed_tools is None:
                allowed_tool_names = allowed_tool_names
            elif allowed_tool_names is None:
                allowed_tool_names = set(mode_allowed_tools)
            else:
                allowed_tool_names &= set(mode_allowed_tools)
        
        while True:
            # Auto-prune old tool outputs (OpenCode-style)
            # Check before compression to free space first
            if self._auto_compress:
                pruned = self.context.prune_tool_outputs()
                if pruned > 0 and self.on_stream:
                    self.on_stream(f"\n[Pruned {pruned} tokens of old tool outputs]\n")
            
            # Auto-compress if needed
            if self.context.should_compress() and self._auto_compress:
                summary = await self.context.auto_compress(self.model_client)
                if summary and self.on_stream:
                    self.on_stream(f"\n[Context compressed: {len(summary)} chars summarized]\n")
            # Warn if approaching compression threshold
            elif self.context.should_warn_compression() and self.on_stream:
                self.on_stream("\n⚠️ [Context filling up, consider /compact]\n")
            
            if self._cancelled:
                yield StreamChunk(content="\n[已中断当前操作]", finish_reason="cancelled")
                self._cancelled = False
                return
            
            messages = self.context.build_messages(extra_system_prompts=extra_system_prompts)
            tool_specs = self.tools.to_openai_tools(allowed_names=allowed_tool_names)
            if not tool_specs:
                tool_specs = None
            
            # Log model request
            debug.log_model_request(
                messages=messages,
                model=self.model_client.current_model,
                tools=tool_specs
            )
            
            tool_calls_collected = []
            current_tool_id = None
            current_tool_name = ""
            current_tool_args = ""
            
            full_content = ""
            full_reasoning = ""
            is_tool_turn = False
            
            async for chunk in self.model_client.stream(messages, tools=tool_specs):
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
                
                # Handle tool calls in chunks
                if chunk.tool_call:
                    is_tool_turn = True
                    tc = chunk.tool_call
                    if tc.get("id"):
                        # If we have a previous tool call being built, save it
                        if current_tool_id:
                            tool_calls_collected.append({
                                "id": current_tool_id,
                                "name": current_tool_name,
                                "arguments": current_tool_args
                            })
                        
                        # Start new tool call
                        current_tool_id = tc.get("id")
                        current_tool_name = tc.get("name", "")
                        current_tool_args = tc.get("arguments", "")
                    else:
                        # Append arguments
                        current_tool_args += tc.get("arguments", "")

                if chunk.finish_reason == "tool_calls":
                    is_tool_turn = True
            
            # Save the last tool call if any
            if current_tool_id:
                tool_calls_collected.append({
                    "id": current_tool_id,
                    "name": current_tool_name,
                    "arguments": current_tool_args
                })

            if is_tool_turn and tool_calls_collected:
                # 1. Add assistant message with tool_calls to context
                from codeflow.agent.context import ToolCall
                tool_call_objs = [
                    ToolCall(
                        id=tc["id"],
                        type="function",
                        name=tc["name"],
                        arguments=tc["arguments"]
                    )
                    for tc in tool_calls_collected
                ]
                self.context.add_message(
                    role="assistant",
                    content=full_content or None,
                    tool_calls=tool_call_objs
                )

                # 2. Execute all tool calls
                for tc in tool_calls_collected:
                    result = await self._execute_tool(tc, allowed_tools=allowed_tool_names)
                    # Add each tool result message
                    self.context.add_message(
                        role="tool",
                        content=result,
                        tool_call_id=tc["id"]
                    )
                
                # Auto-prune after tool execution if context is getting full
                if self._auto_compress and self.context.should_warn_compression():
                    self.context.prune_tool_outputs()
                
                if self._cancelled:
                    yield StreamChunk(content="\n[已中断当前操作]", finish_reason="cancelled")
                    self._cancelled = False
                    return
                
                # 3. Continue to let the model see the results
                continue
            else:
                # Regular message (non-tool turn)
                if full_content:
                    debug.log_model_response(full_content, full_reasoning)
                    self.context.add_message("assistant", full_content)
                    self.context.record_response_length(
                        len(self.context.system_layer._encoder.encode(full_content))
                    )
                break
    
    async def _execute_tool(
        self,
        tool_call: dict,
        allowed_tools: Optional[set[str]] = None,
    ) -> str:
        """Execute a tool call and return result"""
        name = tool_call.get("name")
        args_str = tool_call.get("arguments", "{}")
        call_id = tool_call.get("id", f"{name}-{time.time()}")

        if allowed_tools is not None and name not in allowed_tools:
            return f"Error: Tool '{name}' is not allowed for this request"
        
        try:
            args = json.loads(args_str) if args_str else {}
        except json.JSONDecodeError as e:
            debug.log_error(e, f"Failed to parse tool arguments for {name}")
            return f"Error: Invalid JSON arguments: {args_str}"
        
        tool = self.tools.get(name)
        if not tool:
            return f"Error: Unknown tool: {name}"
        
        # Log tool call
        debug.log_tool_call(name, args, call_id)
        
        # Call on_tool_start callback
        if self.on_tool_start:
            try:
                self.on_tool_start(name, args, call_id)
            except Exception as e:
                debug.log_error(e, f"Error in on_tool_start callback for {name}")
        
        # Keep legacy callback for backward compatibility
        if self.on_tool_call:
            try:
                self.on_tool_call(name, args)
            except Exception as e:
                debug.log_error(e, f"Error in on_tool_call callback for {name}")
        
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
        
        # Log tool result
        debug.log_tool_result(name, result, elapsed_ms, call_id)
        
        # Call on_tool_end callback
        if self.on_tool_end:
            try:
                self.on_tool_end(name, result, elapsed_ms, call_id)
            except Exception as e:
                debug.log_error(e, f"Error in on_tool_end callback for {name}")
        
        return result
    
    async def run_task(
        self,
        user_input: str,
        collaboration_mode: Optional[CollaborationMode] = None,
        system_prompts: Optional[list[str]] = None,
        allowed_tools: Optional[set[str]] = None,
    ) -> str:
        """Run a task and return final response"""
        full_response = []
        async for chunk in self.process(
            user_input,
            collaboration_mode=collaboration_mode,
            system_prompts=system_prompts,
            allowed_tools=allowed_tools,
        ):
            if chunk.content:
                full_response.append(chunk.content)
        return "".join(full_response)
    
    async def execute_skill(self, skill_name: str, input_text: str) -> str:
        """Execute a skill, optionally as a subagent"""
        from codeflow.stats import get_stats
        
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
                on_stream=self.on_stream,
                on_tool_start=self.on_tool_start,
                on_tool_end=self.on_tool_end,
            )
            
            # Record stats for subagent execution
            stats = get_stats()
            stats.start_api_call()
            input_tokens = self.context.count_tokens()
            
            result = await subagent.run(input_text)
            
            # Record completion stats
            output_tokens = len(result.content.split()) if result.content else 0
            stats.end_api_call(
                model_name=self.model_client.current_model or "unknown",
                input_tokens=input_tokens,
                output_tokens=output_tokens
            )
            
            return result.content if result.success else f"Error: {result.error}"
        else:
            # Inject prompt directly
            self.context.add_message("system", skill.get_system_prompt(input=input_text))
            return "Skill prompt injected into context"
    
    def list_skills(self) -> list[str]:
        """List available skills"""
        return self.skills.list_names()
