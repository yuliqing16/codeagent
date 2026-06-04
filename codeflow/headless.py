"""Headless mode for terminal direct invocation"""

import asyncio
import os
import sys
import time
from dataclasses import dataclass
from codeflow.config import load_settings
from codeflow.config.settings import save_settings
from codeflow import debug as debug_module
from codeflow.bootstrap import build_runtime
from codeflow.collaboration import CollaborationMode
from codeflow.commands.setup import build_builtin_command_registry
from codeflow.commands.service import CommandService
from codeflow.stats import get_stats
from codeflow.utils.clipboard import copy_to_clipboard


@dataclass(eq=True)
class HeadlessResult:
    success: bool
    content: str
    error: str
    exit_code: int


class HeadlessRunner:
    """Non-interactive runner for terminal direct invocation"""
    
    def __init__(self, debug: bool = False):
        self.debug = debug
        self.settings = load_settings()
        runtime = build_runtime(
            settings=self.settings,
            cwd=os.getcwd(),
            on_user_question=self._on_user_question,
        )
        self.model_client = runtime.model_client
        self.tools = runtime.tools
        self.agent = runtime.agent
        self.command_ui = "headless"
        self.command_registry = build_builtin_command_registry(cwd=os.getcwd(), agent=self.agent)
        self.command_service = CommandService(self.command_registry)

    def action_clear_context(self):
        self.agent.context.clear()

    def sync_model_client_from_settings(self):
        sync_active = getattr(type(self.settings.model), "sync_active_endpoint", None)
        if callable(sync_active):
            self.settings.model.sync_active_endpoint()
        configure = getattr(self.model_client, "configure_endpoints", None)
        endpoints = getattr(self.settings.model, "endpoints", None)
        if callable(configure) and isinstance(endpoints, list):
            configure(
                endpoints,
                current_endpoint=getattr(self.settings.model, "current_endpoint", "default"),
            )
        self.model_client.current_model = getattr(self.settings.model, "current_model", "")

    def set_current_model(self, model_id: str):
        set_current_model = getattr(type(self.settings.model), "set_current_model", None)
        if callable(set_current_model):
            self.settings.model.set_current_model(model_id)
        else:
            self.settings.model.current_model = model_id
        self.sync_model_client_from_settings()

    def exit(self):
        pass
    
    def _print_tool_start(self, name: str, args: dict, call_id: str):
        """Print tool call start"""
        print(f"\n\033[33m▸ Tool Call:\033[0m \033[1m{name}\033[0m")
        print(f"  \033[90mArgs:\033[0m {self._format_args(args)}")
        print(f"  \033[90mID:\033[0m {call_id}")
        sys.stdout.flush()
    
    def _print_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
        """Print tool call result"""
        is_error = result.startswith("Error:")
        status = "\033[31m✗ Error\033[0m" if is_error else "\033[32m✓ Done\033[0m"
        elapsed = f"{elapsed_ms:.0f}ms" if elapsed_ms < 1000 else f"{elapsed_ms/1000:.1f}s"
        
        print(f"\n  {status} ({elapsed})")
        # Print result (truncated if too long)
        if len(result) > 500:
            print(f"  \033[90mResult:\033[0m")
            print(f"  \033[37m{result[:500]}...\033[0m")
            print(f"  \033[90m({len(result)} chars total)\033[0m")
        else:
            print(f"  \033[90mResult:\033[0m")
            print(f"  \033[37m{result}\033[0m")
        sys.stdout.flush()
        
        # Record stats
        get_stats().record_tool_call(
            name=name,
            call_id=call_id,
            elapsed_ms=elapsed_ms,
            is_error=is_error,
        )
    
    def _format_args(self, args: dict) -> str:
        """Format args for display"""
        import json
        try:
            s = json.dumps(args, ensure_ascii=False)
            if len(s) > 100:
                return s[:100] + "..."
            return s
        except Exception:
            return str(args)

    async def _on_user_question(self, questions: list[dict]) -> list[dict]:
        """Report questions in non-interactive mode without blocking on stdin."""
        print("\n\033[33m? User input requested but headless mode is non-interactive.\033[0m")
        for question in questions:
            header = question.get("header", "Question")
            text = question.get("question", "")
            print(f"  [{header}] {text}")
        sys.stdout.flush()
        return []
    
    async def _run_command(self, message: str) -> HeadlessResult:
        try:
            execution = await self.command_service.execute(message, self)
            result = execution.result
            if result is None:
                return HeadlessResult(success=True, content="", error="", exit_code=0)

            if result.require_input:
                prompt = result.prompt or "Command requires interactive input."
                print(prompt)
                return HeadlessResult(success=False, content=prompt, error=prompt, exit_code=1)

            output_parts = []
            if result.message:
                output_parts.append(result.message)
                print(result.message)

            for action in result.actions or []:
                action_output = await self._render_command_action(action)
                if action_output:
                    output_parts.append(action_output)

            if execution.command is not None and execution.command.name in {"auth", "model", "endpoints"}:
                save_settings(self.settings)

            content = "\n".join(part for part in output_parts if part)
            return HeadlessResult(
                success=result.success,
                content=content,
                error="" if result.success else content,
                exit_code=0 if result.success else 1,
            )
        except Exception as exc:
            print(f"\n\033[31mCommand error: {exc}\033[0m", file=sys.stderr)
            return HeadlessResult(success=False, content="", error=str(exc), exit_code=1)

    async def _render_command_action(self, action) -> str:
        payload = action.payload or {}

        if action.type == "append_message":
            content = str(payload.get("content", ""))
            if content:
                print(content)
            return content

        if action.type == "set_mode":
            mode_value = str(payload.get("mode", ""))
            try:
                self.agent.set_collaboration_mode(CollaborationMode(mode_value))
            except ValueError:
                return ""
            message = f"Mode: {self.agent.collaboration_mode.label}"
            print(message)
            return message

        if action.type == "start_agent_turn":
            prompt = str(payload.get("prompt", "")).strip()
            if not prompt:
                return ""
            mode = None
            mode_value = payload.get("mode")
            if mode_value:
                try:
                    mode = CollaborationMode(str(mode_value))
                except ValueError:
                    mode = None
            allowed_tools_payload = payload.get("allowed_tools")
            allowed_tools = None
            if isinstance(allowed_tools_payload, list):
                allowed_tools = {str(tool) for tool in allowed_tools_payload}
            model = str(payload.get("model", "")).strip() or None
            run_kwargs = {
                "collaboration_mode": mode,
                "allowed_tools": allowed_tools,
                "model": model,
                "as_subagent": bool(payload.get("subagent")),
                "subagent_type": str(payload.get("subagent_type", "")).strip() or None,
            }
            if "allow_writes" in payload:
                run_kwargs["allow_writes"] = bool(payload.get("allow_writes"))
            result = await self._run_agent_message(prompt, **run_kwargs)
            if not result.success:
                raise RuntimeError(result.error)
            return result.content

        if action.type == "copy_to_clipboard":
            text = str(payload.get("text", ""))
            if text:
                if not copy_to_clipboard(text):
                    print(text)

        if action.type == "open_model_picker":
            message = "Model picker is not available in headless mode. Use /model <model_id>."
            print(message)
            return message

        if action.type == "open_endpoint_manager":
            message = "Endpoint manager is not available in headless mode. Use /auth or edit config.yaml."
            print(message)
            return message

        return ""

    async def _run_agent_message(
        self,
        message: str,
        collaboration_mode: CollaborationMode | None = None,
        allowed_tools: set[str] | None = None,
        model: str | None = None,
        as_subagent: bool = False,
        subagent_type: str | None = None,
        allow_writes: bool | None = None,
    ) -> HeadlessResult:
        """Run a message through the agent and return the final response."""
        # Validate configuration
        if not self.model_client.api_key:
            print("\033[31mError: No API key configured.\033[0m", file=sys.stderr)
            print("Set OPENAI_API_KEY environment variable or configure in ~/.codeflow/config.yaml", file=sys.stderr)
            return HeadlessResult(success=False, content="", error="No API key configured.", exit_code=1)

        original_model = self.model_client.current_model
        original_settings_model = getattr(self.settings.model, "current_model", None)
        original_settings_endpoint = getattr(self.settings.model, "current_endpoint", None)
        if model:
            self.set_current_model(model)

        if not self.model_client.current_model:
            print("\033[31mError: No model selected.\033[0m", file=sys.stderr)
            print("Add 'current_model: your-model-name' to ~/.codeflow/config.yaml", file=sys.stderr)
            return HeadlessResult(success=False, content="", error="No model selected.", exit_code=1)
        
        # Set up callbacks
        self.agent.on_tool_start = self._print_tool_start
        self.agent.on_tool_end = self._print_tool_end
        
        print(f"\033[36m◆ User:\033[0m {message}")
        print()
        sys.stdout.flush()
        
        full_content = ""
        full_reasoning = ""
        
        try:
            if as_subagent:
                subagent_kwargs = {
                    "collaboration_mode": collaboration_mode,
                    "allowed_tools": allowed_tools,
                    "subagent_type": subagent_type,
                }
                if allow_writes is not None:
                    subagent_kwargs["allow_writes"] = allow_writes
                if model is not None:
                    subagent_kwargs["model"] = model
                full_content = await self.agent.run_command_subagent(
                    message,
                    **subagent_kwargs,
                )
                if full_content:
                    print(full_content, end="", flush=True)
            else:
                async for chunk in self.agent.process(
                    message,
                    collaboration_mode=collaboration_mode,
                    allowed_tools=allowed_tools,
                ):
                    # Stream reasoning content
                    if chunk.reasoning_content:
                        full_reasoning += chunk.reasoning_content

                    # Stream main content
                    if chunk.content:
                        full_content += chunk.content
                        print(chunk.content, end="", flush=True)

            # Final newline after content
            if full_content:
                print()  # Add final newline
            
            return HeadlessResult(success=True, content=full_content, error="", exit_code=0)
            
        except Exception as e:
            print(f"\n\033[31mError: {str(e)}\033[0m", file=sys.stderr)
            return HeadlessResult(success=False, content="", error=str(e), exit_code=1)
        finally:
            if model:
                self.settings.model.current_model = original_settings_model
                if original_settings_endpoint is not None:
                    self.settings.model.current_endpoint = original_settings_endpoint
                self.sync_model_client_from_settings()
                self.model_client.current_model = original_model

    async def run(self, message: str) -> HeadlessResult:
        """Run a message or slash command and return the final response."""
        try:
            if message.strip().startswith("/"):
                return await self._run_command(message)
            return await self._run_agent_message(message)
        finally:
            # Output summary report
            stats = get_stats()
            stats.finish()
            report = stats.format_report()
            print(report, file=sys.stderr)
    
    async def close(self):
        """Clean up resources"""
        await self.model_client.close()


async def run_headless(message: str, debug: bool = False) -> HeadlessResult:
    """Run in headless mode with the given message"""
    runner = HeadlessRunner(debug=debug)
    try:
        return await runner.run(message)
    finally:
        await runner.close()
