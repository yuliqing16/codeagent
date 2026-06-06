"""Agent core - main orchestration logic"""

import copy
import json
import time
import uuid
import asyncio
import hashlib
from typing import AsyncIterator, Optional, Callable
from codeflow.agent.context import ContextManager
from codeflow.model.client import OpenAIClient, StreamChunk
from codeflow.tools.registry import ToolRegistry
from codeflow.skills.base import Skill
from codeflow.skills.loader import SkillLoader
from codeflow.agent.subagent.types import SubAgentResult, SubAgentEvent
from codeflow.agent.subagent.manager import SubAgentSystem
from codeflow.agent.subagent.role import AgentRoleLoader
from codeflow.project_context import load_project_docs_for_path
from codeflow.agent.tool_execution import (
    aggregate_tool_call_chunks,
    parse_tool_arguments,
    run_tool_batch,
    run_tool,
)
from codeflow.collaboration import (
    CollaborationMode,
    get_mode_allowed_tools,
    get_mode_system_prompts,
)
from codeflow import debug


class Agent:
    """Main agent orchestrating LLM, tools, and context"""

    TODO_NUDGE_THRESHOLD = 3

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
        on_subagent_event: Optional[Callable[[SubAgentEvent], None]] = None,
        auto_compress: bool = True,
        on_context_compressed: Optional[Callable[[str], None]] = None,
        on_user_question: Optional[Callable] = None,
        on_collaboration_mode_change: Optional[Callable[[CollaborationMode], None]] = None,
        default_tool_timeout_ms: Optional[int] = 300_000,
        verification_status=None,
        agent_roles=None,
        subagent_max_threads: int = 6,
        subagent_max_depth: int = 1,
        subagent_default_max_turns: int = 50,
        subagent_default_timeout: float = 1800.0,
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
        self.on_subagent_event = on_subagent_event
        self._auto_compress = auto_compress
        self.on_context_compressed = on_context_compressed
        self.on_user_question = on_user_question
        self._agent_roles = agent_roles
        self.on_collaboration_mode_change = on_collaboration_mode_change
        self.default_tool_timeout_ms = default_tool_timeout_ms
        self.verification_status = verification_status
        self._subagent_max_threads = subagent_max_threads
        self._subagent_max_depth = subagent_max_depth
        self._subagent_default_max_turns = subagent_default_max_turns
        self._subagent_default_timeout = subagent_default_timeout
        self.collaboration_mode = CollaborationMode.BUILD
        self._cancelled = False
        self._tool_turns_since_todo = 0
        self.subagent_system: SubAgentSystem | None = None
        self._cache_keepalive_task: Optional[asyncio.Task] = None
        
        # Update available skills in context
        skill_list = []
        for name, skill in self.skills.skills.items():
            skill_list.append(f"- **{name}**: {skill.description}")
        
        self.context.system_layer.update_vars({
            "AVAILABLE_SKILLS": "\n".join(skill_list)
        })
        
        # Register skill tools
        from codeflow.tools.skills import SkillTool
        self.tools.register(SkillTool(self))
    
    def cancel(self):
        """Cancel the current operation"""
        self._cancelled = True
    
    def reset_cancel(self):
        """Reset cancellation state for new request"""
        self._cancelled = False

    # ------------------------------------------------------------------
    # Cache keep-alive
    # ------------------------------------------------------------------

    _CACHE_KEEPALIVE_INTERVAL = 30  # seconds between pings

    def _start_cache_keepalive(self) -> None:
        """Start a background task that periodically pings the API
        to prevent the provider's prefix-cache from expiring.

        DeepSeek's prefix-cache has a TTL (typically 60-300 s).  When
        the user pauses to think or type, the gap between requests can
        exceed this TTL, causing the next request to cold-start.
        The keep-alive sends a minimal request (system message + tools,
        max_tokens=1) every ``_CACHE_KEEPALIVE_INTERVAL`` seconds so the
        cached prefix stays warm.
        """
        if self._cache_keepalive_task is not None:
            return  # Already running
        self._cache_keepalive_task = asyncio.create_task(
            self._cache_keepalive_loop()
        )

    def _stop_cache_keepalive(self) -> None:
        """Cancel the background keep-alive task."""
        task = self._cache_keepalive_task
        self._cache_keepalive_task = None
        if task is not None and not task.done():
            task.cancel()

    async def _cache_keepalive_loop(self) -> None:
        """Background loop sending periodic cache pings."""
        try:
            while True:
                await asyncio.sleep(self._CACHE_KEEPALIVE_INTERVAL)
                try:
                    # Build the current system message and send a minimal
                    # keep-alive request.  Include tool specs so the
                    # tool-definition portion of the prefix is also kept warm.
                    messages = self.context.build_messages()
                    tool_specs = self.tools.to_openai_tools()
                    if not tool_specs:
                        tool_specs = None
                    # Only send the stable prefix (first 1-3 messages)
                    # to minimise latency and cost.
                    warmup_msgs = messages[:3] if len(messages) >= 3 else messages
                    await self.model_client._warm_cache(
                        warmup_msgs,
                        self.model_client.current_model,
                        tools=tool_specs,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception:
                    pass  # Keep-alive failure is non-fatal
        except asyncio.CancelledError:
            pass  # Normal shutdown

    def set_collaboration_mode(self, mode: CollaborationMode) -> None:
        """Set the active collaboration mode."""
        if self.collaboration_mode is mode:
            return
        self.collaboration_mode = mode
        if self.on_collaboration_mode_change:
            try:
                self.on_collaboration_mode_change(mode)
            except Exception as e:
                debug.log_error(e, "Error in on_collaboration_mode_change callback")
    
    async def process(
        self,
        user_input: str,
        collaboration_mode: Optional[CollaborationMode] = None,
        system_prompts: Optional[list[str]] = None,
        allowed_tools: Optional[set[str]] = None,
    ) -> AsyncIterator[StreamChunk]:
        """Process a user message with optional per-request overlays."""
        self._cancelled = False
        self._stop_cache_keepalive()

        if collaboration_mode is not None:
            self.set_collaboration_mode(collaboration_mode)

        debug.log_user_input(user_input)
        
        self.context.add_message("user", user_input)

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
                if summary and self.on_context_compressed:
                    try:
                        self.on_context_compressed(self.context.conversation_layer.summary or summary)
                    except Exception as e:
                        debug.log_error(e, "Error in on_context_compressed callback")
                if summary and self.on_stream:
                    self.on_stream(f"\n[Context compressed: {len(summary)} chars summarized]\n")
            # Warn if approaching compression threshold
            elif self.context.should_warn_compression() and self.on_stream:
                self.on_stream("\n[Context filling up, consider /compact]\n")
            
            if self._cancelled:
                yield StreamChunk(content="\n[Operation cancelled]", finish_reason="cancelled")
                self._cancelled = False
                return
            
            extra_system_prompts = [
                *get_mode_system_prompts(self.collaboration_mode),
                *(system_prompts or []),
            ]
            allowed_tool_names = None if allowed_tools is None else set(allowed_tools)
            mode_allowed_tools = get_mode_allowed_tools(
                self.collaboration_mode,
                self.tools.list_names(),
            )
            if mode_allowed_tools is None:
                pass
            elif allowed_tool_names is None:
                allowed_tool_names = set(mode_allowed_tools)
            else:
                allowed_tool_names &= set(mode_allowed_tools)

            self._inject_plan_state()
            messages = self.context.build_messages(extra_system_prompts=extra_system_prompts)
            tool_specs = self.tools.to_openai_tools(allowed_names=allowed_tool_names)
            if not tool_specs:
                tool_specs = None

            # Warmup: if context was compressed/pruned, rebuild prefix cache.
            # Include tool specs in the warmup request — most API providers
            # (DeepSeek, Anthropic, OpenAI) incorporate tool definitions into
            # the cached prefix.  Without them, the warmup request has a
            # different token sequence and the prefix-cache does not hit.
            if self.context._needs_warmup:
                warmup_msgs = messages[:3] if len(messages) >= 3 else messages
                try:
                    from codeflow.stats import get_stats
                    success = await self.model_client._warm_cache(
                        warmup_msgs, self.model_client.current_model,
                        tools=tool_specs,
                    )
                    if success:
                        warmup_tokens = sum(
                            len(self.context.system_layer._encoder.encode(json.dumps(m)))
                            for m in warmup_msgs
                        )
                        get_stats().record_warmup_call(
                            model_name=self.model_client.current_model,
                            input_tokens=warmup_tokens,
                        )
                except Exception:
                    pass  # Warmup failure is non-fatal
                self.context._clear_warmup_flag()
            
            token_estimate = None
            try:
                token_estimate = self.model_client._estimate_request_tokens(messages, tool_specs)
            except Exception:
                token_estimate = None

            # Log model request
            debug.log_model_request(
                messages=messages,
                model=self.model_client.current_model,
                tools=tool_specs,
                metadata={
                    "collaboration_mode": self.collaboration_mode.value,
                    "allowed_tools": sorted(allowed_tool_names) if allowed_tool_names is not None else "all",
                    "tool_count": len(tool_specs or []),
                    "message_count": len(messages),
                },
                token_estimate=token_estimate,
            )
            
            chunk_tool_calls_collected: list[dict] = []
            ordered_tool_calls: list[dict] = []

            full_content = ""
            full_reasoning = ""
            stream_started_at = time.perf_counter()
            last_finish_reason: Optional[str] = None
            is_tool_turn = False
            cancelled_mid_stream = False
            timed_out = False

            async for chunk in self.model_client.stream(messages, tools=tool_specs):
                if chunk.finish_reason:
                    last_finish_reason = chunk.finish_reason

                # Honor cancellation as soon as the user requests it so long
                # streaming responses stop immediately.
                if self._cancelled:
                    cancelled_mid_stream = True
                    break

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
                chunk_tool_calls = chunk.tool_calls or ([chunk.tool_call] if chunk.tool_call else [])
                if chunk_tool_calls:
                    is_tool_turn = True
                    chunk_tool_calls_collected.extend(chunk_tool_calls)

                if chunk.finish_reason == "tool_calls":
                    is_tool_turn = True

                if chunk.finish_reason == "timeout":
                    timed_out = True

            ordered_tool_calls = aggregate_tool_call_chunks(chunk_tool_calls_collected)

            if cancelled_mid_stream:
                # Persist any partial assistant content so context stays consistent.
                if full_content:
                    self.context.add_message("assistant", full_content)
                debug.log_model_response(
                    full_content,
                    full_reasoning,
                    finish_reason="cancelled",
                    tool_calls=ordered_tool_calls,
                    elapsed_ms=(time.perf_counter() - stream_started_at) * 1000,
                )
                yield StreamChunk(content="\n[Operation cancelled]", finish_reason="cancelled")
                self._cancelled = False
                return

            # Handle stream timeout — persist partial content so context
            # stays consistent and the user can continue the conversation.
            if timed_out:
                if full_content:
                    self.context.add_message("assistant", full_content)
                debug.log_model_response(
                    full_content,
                    full_reasoning,
                    finish_reason="timeout",
                    tool_calls=ordered_tool_calls,
                    elapsed_ms=(time.perf_counter() - stream_started_at) * 1000,
                )
                yield StreamChunk(
                    content="\n[Stream timed out — partial response received. You can continue the conversation to pick up where it left off.]",
                    finish_reason="timeout",
                )
                return

            if is_tool_turn:
                # Log model response for tool turns (reasoning + any text content)
                debug.log_model_response(
                    full_content,
                    full_reasoning,
                    finish_reason=last_finish_reason or "tool_calls",
                    tool_calls=ordered_tool_calls,
                    elapsed_ms=(time.perf_counter() - stream_started_at) * 1000,
                )

                if not ordered_tool_calls:
                    if full_content:
                        self.context.add_message("assistant", full_content)
                    break

                # 1. Add assistant message with tool_calls to context
                from codeflow.agent.context import ToolCall
                tool_call_objs = [
                    ToolCall(
                        id=tc["id"],
                        type="function",
                        name=tc["name"],
                        arguments=tc["arguments"]
                    )
                    for tc in ordered_tool_calls
                ]
                self.context.add_message(
                    role="assistant",
                    content=full_content or None,
                    tool_calls=tool_call_objs,
                    reasoning_content=full_reasoning or None,
                )

                # 2. Execute tool calls with the harness policy while
                # preserving result order so tool_call_ids line up with the
                # assistant message.  Tool calls are executed in index order
                # (sorted by index from the API response), and results are
                # appended in the same order.  This deterministic ordering is
                # essential for KV-cache / prefix-cache stability: if tool
                # results appeared in different order across requests, the
                # cached prefix would be invalidated.
                results = await self._execute_tool_batch(
                    ordered_tool_calls,
                    allowed_tools=allowed_tool_names,
                )
                for tc, result in zip(ordered_tool_calls, results):
                    self._record_tool_fact(tc, result)
                    self.context.add_message(
                        role="tool",
                        content=result,
                        tool_call_id=tc["id"],
                    )

                # Track TodoWrite usage and inject nudge if needed
                todo_called = any(tc.get("name") == "TodoWrite" for tc in ordered_tool_calls)
                if todo_called:
                    self._tool_turns_since_todo = 0
                else:
                    self._tool_turns_since_todo += 1

                if self._should_nudge_todo():
                    nudge_text = (
                        "<system-reminder>"
                        "You have an active plan but haven't updated TodoWrite recently. "
                        "Mark completed items and advance in_progress before continuing."
                        "</system-reminder>"
                    )
                    last_msg = self.context.conversation_layer.messages[-1]
                    last_msg.content = (last_msg.content or "") + "\n" + nudge_text

                # Auto-prune after tool execution if context is getting full
                if self._auto_compress and self.context.should_warn_compression():
                    self.context.prune_tool_outputs()

                if self._cancelled:
                    yield StreamChunk(content="\n[Operation cancelled]", finish_reason="cancelled")
                    self._cancelled = False
                    return
            else:
                # 3. Continue to let the model see the results
                if full_content:
                    debug.log_model_response(
                        full_content,
                        full_reasoning,
                        finish_reason=last_finish_reason,
                        elapsed_ms=(time.perf_counter() - stream_started_at) * 1000,
                    )
                    self.context.add_message(
                        "assistant",
                        full_content,
                        reasoning_content=full_reasoning or None,
                    )
                    self.context.record_response_length(
                        len(self.context.system_layer._encoder.encode(full_content))
                    )
                break

        # Start cache keep-alive after processing completes.
        # Sends periodic pings to prevent the provider's prefix-cache
        # from expiring while the user is thinking/typing.
        self._start_cache_keepalive()
    
    async def _execute_tool(
        self,
        tool_call: dict,
        allowed_tools: Optional[set[str]] = None,
    ) -> str:
        """Execute a tool call and return result via the shared helper."""
        return await run_tool(
            tool_call=tool_call,
            tool_registry=self.tools,
            allowed_tools=allowed_tools,
            on_tool_start=self.on_tool_start,
            on_tool_end=self.on_tool_end,
            on_tool_call=self.on_tool_call,
            default_timeout_ms=self.default_tool_timeout_ms,
        )

    async def _execute_tool_batch(
        self,
        tool_calls: list[dict],
        allowed_tools: Optional[set[str]] = None,
    ) -> list[str]:
        """Execute a model tool-call batch.

        Pure read-only calls can run together. Calls that mutate files or spawn
        processes are executed in model order so stateful side effects remain
        predictable.
        """
        return await run_tool_batch(
            tool_calls=tool_calls,
            tool_registry=self.tools,
            execute_tool=lambda tc: self._execute_tool(
                tc,
                allowed_tools=allowed_tools,
            ),
        )

    def _record_tool_fact(self, tool_call: dict, result: str) -> None:
        """Keep compact state facts outside lossy chat summarization."""
        args, _ = parse_tool_arguments(tool_call.get("name") or "", tool_call.get("arguments"))
        if not isinstance(args, dict):
            return
        name = tool_call.get("name") or ""
        file_path = args.get("file_path")
        if name in {"Write", "Edit", "MultiEdit", "PatchApply", "RevertOwnChanges"}:
            key = str(file_path or args.get("patch", "")[:40] or name)
            status = "error" if result.lower().startswith("error") else "changed"
            self.context.record_fact("file", key, f"{name} {status}")
        if name == "Verify":
            first = result.splitlines()[0] if result else "Verification: unknown"
            command = args.get("command") or "auto"
            self.context.record_fact("verification", str(command), first.replace("Verification: ", ""))

    def _inject_plan_state(self) -> None:
        """Inject the current plan state into the volatile system message.

        Uses incremental update: only calls set_plan_text when the plan
        actually changed.  This avoids unnecessary cache invalidation of
        the rendered messages cache.  The plan text lives in the volatile
        message (alongside session facts and loaded files), so updating it
        costs no extra KV-cache invalidation beyond what the volatile block
        already pays.
        """
        todo_tool = self.tools.get("TodoWrite")
        if not todo_tool or not hasattr(todo_tool, "get_todos"):
            if self.context._plan_text:
                self.context.set_plan_text("")
            return
        todos = todo_tool.get_todos()
        if not todos:
            if self.context._plan_text:
                self.context.set_plan_text("")
            return
        lines = ["# Active plan (update with TodoWrite after completing each item)"]
        for item in todos:
            icon = "✔" if item.status == "completed" else ("►" if item.status == "in_progress" else "□")
            lines.append(f"  {icon} {item.content}")
        new_text = "\n".join(lines)
        if new_text != self.context._plan_text:
            self.context.set_plan_text(new_text)

    def _should_nudge_todo(self) -> bool:
        """Decide whether to inject a <system-reminder> nudge prompting
        the model to update its TodoWrite plan.

        The nudge fires when:
        1. There is an active plan (TodoWrite has been called and todos exist)
        2. The model has executed TODO_NUDGE_THRESHOLD tool-call turns
           without calling TodoWrite
        3. The plan is not yet fully completed (some items are still
           pending or in_progress)

        This mirrors Claude Code's approach of injecting <system-reminder>
        tags into tool results when task tools haven't been used recently.
        """
        if self._tool_turns_since_todo < self.TODO_NUDGE_THRESHOLD:
            return False
        todo_tool = self.tools.get("TodoWrite")
        if not todo_tool or not hasattr(todo_tool, "get_todos"):
            return False
        todos = todo_tool.get_todos()
        if not todos:
            return False
        return any(t.status != "completed" for t in todos)

    def _create_subagent_context(self) -> ContextManager:
        """Create an isolated context seeded with the same stable prefix.

        The subagent gets the same system prompt, project docs, overlays,
        and environment as the parent.  This ensures the KV-cache prefix
        from the parent session can be reused by the subagent session
        when hitting the same model endpoint, and that the subagent has
        all the project context it needs.

        The subagent does NOT inherit conversation history or loaded
        files – those would bloat the subagent's limited context window
        and the parent already has them.
        """
        sub_context = ContextManager(
            max_tokens=self.context.max_tokens,
            compress_threshold=self.context.compress_threshold,
            warn_threshold=self.context.warn_threshold,
            prune_protect_tokens=self.context.prune_protect_tokens,
            prune_minimum_tokens=self.context.prune_minimum_tokens,
        )
        # Share the same stable system prompt
        sub_context.system_layer.set_prompt(self.context.system_layer.prompt)
        sub_context.system_layer.dynamic_vars = dict(self.context.system_layer.dynamic_vars)

        # Share project docs (sorted deterministically)
        for name in sorted(self.context.project_docs_layer.docs.keys()):
            sub_context.add_project_doc(name, self.context.project_docs_layer.docs[name])

        # Share overlays (sorted by tag deterministically)
        for tag, content in self.context._system_overlays:
            sub_context.add_system_overlay(content, tag=tag)

        # Share environment variables (already stable)
        sub_context._env_vars = dict(self.context._env_vars)

        return sub_context

    def _create_subagent_tool_registry(self, sub_context: ContextManager) -> ToolRegistry:
        """Clone tool objects whose context loader must point at the subagent.

        The subagent does NOT receive the Agent tool (prevents nesting),
        AskUserQuestion, or plan-mode toggle tools (those need the parent
        TUI interaction layer).
        """
        _SUBAGENT_EXCLUDED_TOOLS = {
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
        registry = ToolRegistry()
        sub_read_tracker: set[str] = set()
        sub_read_mtimes: dict[str, float] = {}
        for name in self.tools.list_names():
            if name in _SUBAGENT_EXCLUDED_TOOLS:
                continue
            tool = self.tools.get(name)
            if tool is None:
                continue
            if name == "TodoWrite":
                from codeflow.tools.todo import TodoWriteTool
                cloned_tool = TodoWriteTool()
            else:
                cloned_tool = copy.copy(tool)
            if hasattr(cloned_tool, "read_tracker"):
                cloned_tool.read_tracker = sub_read_tracker
            if hasattr(cloned_tool, "read_mtimes"):
                cloned_tool.read_mtimes = sub_read_mtimes
            if hasattr(cloned_tool, "project_context_loader"):
                workspace_root = getattr(cloned_tool, "workspace_root", None)

                def load_for_subagent(path, root=workspace_root):
                    load_project_docs_for_path(
                        sub_context,
                        path,
                        workspace_root=root,
                    )

                cloned_tool.project_context_loader = load_for_subagent
            # Deep-copy allowed_extra_paths so the subagent gets its own
            # mutable list (needed by BashTool / VerifyTool for skill paths).
            extra_paths = getattr(cloned_tool, "allowed_extra_paths", None)
            if isinstance(extra_paths, list):
                cloned_tool.allowed_extra_paths = list(extra_paths)
            registry.register(cloned_tool)
        return registry

    def create_subagent_system(self) -> SubAgentSystem:
        if self.subagent_system is not None:
            return self.subagent_system

        from codeflow.config.paths import get_global_config_dir, get_project_config_dir
        project_dir = get_project_config_dir()
        global_dir = get_global_config_dir()

        global_agents = global_dir / "agents" if global_dir else None
        project_agents = project_dir / "agents" if project_dir else None

        role_loader = AgentRoleLoader(
            global_agents_dir=global_agents if global_agents and global_agents.exists() else None,
            project_agents_dir=project_agents if project_agents and project_agents.exists() else None,
            agent_roles=self._agent_roles,
            default_max_turns=self._subagent_default_max_turns,
            default_timeout=self._subagent_default_timeout,
        )

        self.subagent_system = SubAgentSystem(
            model_client=self.model_client,
            role_loader=role_loader,
            max_threads=self._subagent_max_threads,
            max_depth=self._subagent_max_depth,
            default_max_turns=self._subagent_default_max_turns,
            default_timeout=self._subagent_default_timeout,
            on_event=self.on_subagent_event,
            create_subagent_context=self._create_subagent_context,
            create_subagent_tool_registry=self._create_subagent_tool_registry,
            parent_messages=lambda: list(self.context.conversation_layer.messages),
        )
        return self.subagent_system

    async def initialize_subagent_system(self) -> SubAgentSystem:
        return self.create_subagent_system()

    async def run_command_subagent(
        self,
        input_text: str,
        allowed_tools: Optional[set[str]] = None,
        collaboration_mode: Optional[CollaborationMode] = None,
        model: Optional[str] = None,
        subagent_type: Optional[str] = None,
        allow_writes: Optional[bool] = None,
    ) -> str:
        system = await self.initialize_subagent_system()

        if subagent_type is not None:
            try:
                role = system.role_loader.resolve(subagent_type, model_client=self.model_client)
            except ValueError as exc:
                return f"SubAgent failed: {exc}"
            effective_allow_writes = role.allow_writes if allow_writes is None else bool(allow_writes)
            handle = await system.spawn(
                input_text,
                agent_type=subagent_type,
                instructions=role.instructions,
                model=model or role.model,
                tools=role.tools,
                allow_writes=effective_allow_writes,
            )
            result = await system.wait_completion(handle.task_id, timeout=system.default_timeout)
            content = self._format_subagent_result(result)
        else:
            request_mode = collaboration_mode or self.collaboration_mode
            mode_allowed_tools = get_mode_allowed_tools(request_mode, self.tools.list_names())

            if mode_allowed_tools is None:
                subagent_tools = None if allowed_tools is None else sorted(allowed_tools)
            elif allowed_tools is None:
                subagent_tools = sorted(mode_allowed_tools)
            else:
                subagent_tools = sorted(set(allowed_tools) & set(mode_allowed_tools))

            default_prompt = (
                "You are a focused coding assistant running as an isolated subagent. "
                "Complete the assigned task efficiently. "
                "Use available tools as needed. "
                "Return a clear summary of what you did."
            )
            mode_prompts = get_mode_system_prompts(request_mode)
            system_prompt = "\n\n".join([default_prompt, *mode_prompts])

            handle = await system.spawn(
                input_text,
                agent_type="general-purpose",
                instructions=system_prompt,
                model=model,
                tools=subagent_tools,
                allow_writes=bool(allow_writes),
            )
            result = await system.wait_completion(handle.task_id, timeout=system.default_timeout)
            content = self._format_subagent_result(result)

        self.context.add_message("user", input_text)
        self.context.add_message("assistant", content)

        encoder = getattr(self.context.system_layer, "_encoder", None)
        if encoder is not None:
            self.context.record_response_length(len(encoder.encode(content)))

        return content

    @staticmethod
    def _format_subagent_result(result: "SubAgentResult") -> str:
        """Format a SubAgentResult for display, including partial results on max-turns."""
        if result.success and result.content:
            if result.error:
                return f"{result.content}\n\n(Warning: {result.error})"
            return result.content
        if result.content:
            return f"{result.content}\n\n(Error: {result.error or 'unknown error'})"
        return f"SubAgent failed: {result.error or 'unknown error'}"
    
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
    
    def _register_skill_path(self, skill: Skill) -> None:
        """Register the skill's directory as an allowed extra path.

        For Bash/Verify, this allows the skill dir as a workdir.
        For Write/Edit/MultiEdit/Format/RevertOwnChanges/PatchApply, this
        allows writing to the skill dir even though it may be outside the
        workspace (e.g. global skills in ~/.codeflow/skills/).
        """
        skill_dir = skill.path.resolve()
        for tool_name in (
            "Bash", "Verify", "Write", "Edit", "MultiEdit",
            "Format", "RevertOwnChanges", "PatchApply",
        ):
            tool = self.tools.get(tool_name)
            if tool is None:
                continue
            extra_paths = getattr(tool, "allowed_extra_paths", None)
            if extra_paths is not None and skill_dir not in extra_paths:
                extra_paths.append(skill_dir)

    async def execute_skill(self, skill_name: str, input_text: str) -> str:
        """Execute a skill, optionally as a subagent"""
        skill = self.skills.get(skill_name)
        if not skill:
            return f"Error: Skill '{skill_name}' not found"
        
        # Ensure the skill's directory is accessible as a workdir for
        # Bash / Verify so that skill-local scripts can be executed.
        self._register_skill_path(skill)
        skill_dir = skill.path.resolve()

        if skill.config.as_subagent:
            system = await self.initialize_subagent_system()
            skill_tools = skill.config.allowed_tools if skill.config.allowed_tools else None
            skill_allow_writes = self._tool_list_requests_write_access(skill_tools)
            handle = await system.spawn(
                input_text,
                agent_type="general-purpose",
                instructions=skill.get_system_prompt(input=input_text),
                tools=skill_tools,
                allow_writes=skill_allow_writes,
            )
            # Make Bash / Verify inside the subagent run from the skill
            # directory by default, so relative script references in the
            # skill prompt (e.g. "python one.py") resolve correctly.
            thread = system._registry._slots.get(handle.task_id)
            if thread is not None:
                for tool_name in ("Bash", "Verify"):
                    tool = thread.tool_registry.get(tool_name)
                    if tool is not None and hasattr(tool, "default_workdir"):
                        tool.default_workdir = skill_dir
            result = await system.wait_completion(handle.task_id, timeout=system.default_timeout)
            return result.content if result.success else f"Error: {result.error}"
        else:
            # Inject prompt directly. We tag the overlay by skill name so a
            # subsequent activation of the same skill replaces the previous
            # injection rather than stacking up another copy in the system
            # prompt block.
            self.context.add_system_overlay(
                skill.get_system_prompt(input=input_text),
                tag=f"skill:{skill_name}",
            )
            # Set Bash / Verify default workdir so the main agent also
            # resolves skill-local script paths relative to the skill
            # directory while this overlay is active.
            for tool_name in ("Bash", "Verify"):
                tool = self.tools.get(tool_name)
                if tool is not None and hasattr(tool, "default_workdir"):
                    tool.default_workdir = skill_dir
            return "Skill prompt injected into context"
    
    def list_skills(self) -> list[str]:
        """List available skills"""
        return self.skills.list_names()

    def _tool_list_requests_write_access(self, tool_names: Optional[list[str]]) -> bool:
        if not tool_names:
            return True
        for name in tool_names:
            tool = self.tools.get(name)
            if tool is None:
                continue
            if getattr(tool, "mutates_files", False) or getattr(tool, "runs_process", False):
                return True
        return False
