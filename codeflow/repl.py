"""Interactive headless REPL mode for terminal direct invocation"""

import asyncio
import json
import os
import readline
import sys
import time
from dataclasses import dataclass
from typing import Optional

from codeflow import __version__
from codeflow.config import load_settings
from codeflow.config.settings import save_settings
from codeflow import debug as debug_module
from codeflow.bootstrap import build_runtime
from codeflow.collaboration import CollaborationMode
from codeflow.commands.base import BaseCommand
from codeflow.commands.service import CommandService
from codeflow.commands.setup import build_builtin_command_registry
from codeflow.stats import get_stats
from codeflow.utils.clipboard import copy_to_clipboard


# ANSI color codes
class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    CYAN = "\033[36m"
    MAGENTA = "\033[35m"
    YELLOW = "\033[33m"
    GREEN = "\033[32m"
    RED = "\033[31m"
    GRAY = "\033[90m"
    WHITE = "\033[37m"


HISTORY_FILE = "~/.codeflow/history.txt"
HISTORY_MAX_LENGTH = 1000


class ReplRunner:
    """Interactive REPL runner for headless terminal usage."""

    def __init__(self, debug: bool = False):
        self.debug = debug
        self.running = False
        self.settings = load_settings()
        runtime = build_runtime(
            settings=self.settings,
            cwd=os.getcwd(),
            on_stream=self._on_stream,
            on_tool_start=self._on_tool_start,
            on_tool_end=self._on_tool_end,
            on_subagent_event=self._on_subagent_event,
            on_user_question=self._on_user_question,
        )
        self.model_client = runtime.model_client
        self.tools = runtime.tools
        self.agent = runtime.agent
        self.command_registry = build_builtin_command_registry(cwd=os.getcwd(), agent=self.agent)
        self.command_service = CommandService(self.command_registry)
        self._pending_command: Optional[BaseCommand] = None
        self._command_app = ReplCommandApp(self)
        self._setup_readline()
        self._thinking_started = False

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
        self.running = False

    def get_basic_stats(self) -> dict:
        return {
            "current_model": self.model_client.current_model or "Not selected",
            "context_tokens": self.agent.context.count_rendered_tokens(),
            "max_context_tokens": self.settings.get_max_context_tokens(),
            "loaded_files": len(self.agent.context.files),
        }

    def _setup_readline(self):
        """Configure readline for input history."""
        try:
            readline.set_completer(None)
            readline.parse_and_bind("tab: complete")
            readline.set_history_length(HISTORY_MAX_LENGTH)

            # Try to load history
            import os
            hist_path = os.path.expanduser(HISTORY_FILE)
            if os.path.exists(hist_path):
                readline.read_history_file(hist_path)
        except (ImportError, OSError):
            pass

    async def _on_user_question(self, questions: list[dict]) -> list[dict]:
        """Ask tool-driven clarification questions in the terminal."""
        answers: list[dict] = []
        for question in questions:
            header = question.get("header", "Question")
            text = question.get("question", "")
            print(f"\n  {C.YELLOW}? {header}:{C.RESET} {text}")
            options = question.get("options", [])
            for index, option in enumerate(options, 1):
                label = option.get("label", "")
                description = option.get("description", "")
                suffix = f" - {description}" if description else ""
                print(f"    {index}. {label}{suffix}")

            raw_answer = await asyncio.to_thread(input, "  Answer: ")
            raw_answer = raw_answer.strip()
            answer = raw_answer
            if raw_answer.isdigit():
                option_index = int(raw_answer) - 1
                if 0 <= option_index < len(options):
                    answer = str(options[option_index].get("label", raw_answer))
            answers.append({
                "header": header,
                "answers": [answer] if answer else [],
            })
        return answers

    def _save_history(self):
        """Save readline history to file."""
        try:
            import os
            hist_path = os.path.expanduser(HISTORY_FILE)
            hist_dir = os.path.dirname(hist_path)
            os.makedirs(hist_dir, exist_ok=True)
            readline.write_history_file(hist_path)
        except (ImportError, OSError):
            pass

    # ── Output formatting ──────────────────────────────────────────────

    def _print_banner(self):
        """Print startup banner."""
        model = self.model_client.current_model or "not set"
        print()
        print(f"  {C.MAGENTA}━━━ CodeFlow v{__version__} ━━━  Model: {model} ━━━{C.RESET}")
        print()
        print(f"  {C.GRAY}Type your message or /help for commands. Ctrl+D to exit.{C.RESET}")
        print()

    def _print_user_input(self, text: str):
        """Print user input prefix (readline already echoes the text)."""
        print()

    def _print_assistant_header(self):
        """Print assistant header once."""
        if not self._thinking_started:
            self._thinking_started = True
            print(f"  {C.MAGENTA}◆ Assistant:{C.RESET}")

    def _on_stream(self, content: str):
        """Handle streaming content from agent (called by agent.on_stream)."""
        self._print_assistant_header()
        sys.stdout.write(content)
        sys.stdout.flush()

    def _on_tool_start(self, name: str, args: dict, call_id: str):
        """Handle tool call start."""
        print()
        print(f"  {C.YELLOW}▸ Tool Call: {C.BOLD}{name}{C.RESET}")
        formatted_args = self._format_args(args)
        print(f"  {C.GRAY}Args: {formatted_args}{C.RESET}")
        sys.stdout.flush()

    def _on_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
        """Handle tool call end."""
        is_error = result.startswith("Error:")
        status = f"{C.RED}✗ Error{C.RESET}" if is_error else f"{C.GREEN}✓ Done{C.RESET}"
        elapsed = f"{elapsed_ms:.0f}ms" if elapsed_ms < 1000 else f"{elapsed_ms / 1000:.1f}s"

        print(f"  {status} ({elapsed})")

        # Print result (truncated if too long)
        max_len = 800
        if len(result) > max_len:
            print(f"  {C.GRAY}Result:{C.RESET}")
            print(f"  {C.WHITE}{result[:max_len]}...{C.RESET}")
            print(f"  {C.GRAY}({len(result)} chars total){C.RESET}")
        else:
            print(f"  {C.GRAY}Result:{C.RESET}")
            print(f"  {C.WHITE}{result}{C.RESET}")
        print()
        sys.stdout.flush()

        get_stats().record_tool_call(
            name=name,
            call_id=call_id,
            elapsed_ms=elapsed_ms,
            is_error=is_error,
        )

    def _on_subagent_event(self, event):
        """Handle subagent events in REPL."""
        from codeflow.agent.subagent.types import SubAgentEvent
        if not isinstance(event, SubAgentEvent):
            return
        if event.event_type == "started":
            desc = event.description[:50] if event.description else event.task_id
            print(f"  {C.MAGENTA}🤖 SubAgent [{desc}]: started{C.RESET}", flush=True)
        elif event.event_type == "tool_start":
            name = event.data.get("name", "")
            target = event.data.get("target", "")
            target_part = f" {target[:40]}" if target else ""
            print(f"  {C.GRAY}  ▸ {name}{target_part}{C.RESET}", flush=True)
        elif event.event_type == "completed":
            desc = event.description[:50] if event.description else event.task_id
            print(f"  {C.GREEN}✓ SubAgent [{desc}]: completed{C.RESET}", flush=True)
        elif event.event_type in ("error", "timeout"):
            desc = event.description[:50] if event.description else event.task_id
            err = event.data.get("error", "")
            print(f"  {C.RED}✗ SubAgent [{desc}]: {err}{C.RESET}", flush=True)

    def _format_args(self, args: dict) -> str:
        """Format args for display."""
        try:
            s = json.dumps(args, ensure_ascii=False)
            if len(s) > 120:
                return s[:120] + "..."
            return s
        except Exception:
            return str(args)

    # ── Command handling ───────────────────────────────────────────────

    def _is_command(self, text: str) -> bool:
        """Check if input is a slash command."""
        return text.startswith("/")

    async def _handle_command(self, text: str) -> bool:
        """Handle slash command. Returns False to exit."""
        name, args = self.command_registry.parse(text)
        if name == "history":
            return await self._cmd_history(" ".join(args))
        try:
            execution = await self.command_service.execute(text, self._command_app)
            result = execution.result
            if result is None:
                return True
            return await self._render_command_result(execution.command, result)
        except Exception as e:
            print(f"  {C.RED}Command error: {e}{C.RESET}")
            self._pending_command = None
            return True

    async def _render_command_result(self, command: Optional[BaseCommand], result) -> bool:
        if result.message:
            print(result.message)
        if result.require_input:
            if result.prompt:
                print(result.prompt)
            self._pending_command = command
            return True
        self._pending_command = None
        for action in result.actions or []:
            await self._render_command_action(action)
        if command is not None and command.name in {"auth", "model", "endpoints"}:
            save_settings(self.settings)
        return command is None or command.name != "quit"

    async def _render_command_action(self, action) -> None:
        payload = action.payload or {}
        if action.type == "start_agent_turn":
            prompt = str(payload.get("prompt", "")).strip()
            if prompt:
                mode_value = payload.get("mode")
                mode = None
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
                process_kwargs = {
                    "collaboration_mode": mode,
                    "allowed_tools": allowed_tools,
                    "model": model,
                    "as_subagent": bool(payload.get("subagent")),
                    "subagent_type": str(payload.get("subagent_type", "")).strip() or None,
                }
                if "allow_writes" in payload:
                    process_kwargs["allow_writes"] = bool(payload.get("allow_writes"))
                await self._process_message(prompt, **process_kwargs)
        elif action.type == "set_mode":
            mode_value = str(payload.get("mode", ""))
            try:
                self.agent.set_collaboration_mode(CollaborationMode(mode_value))
            except ValueError:
                return
            print(f"Mode: {self.agent.collaboration_mode.label}")
        elif action.type == "copy_to_clipboard":
            text = str(payload.get("text", ""))
            if text:
                if not copy_to_clipboard(text):
                    print(text)
        elif action.type == "append_message":
            content = str(payload.get("content", ""))
            if content:
                print(content)
        elif action.type == "open_model_picker":
            print("Model picker is not available in REPL mode. Use /model <model_id>.")
        elif action.type == "open_endpoint_manager":
            print("Endpoint manager is not available in REPL mode. Use /auth or edit config.yaml.")

    async def _handle_pending_command(self, user_input: str) -> bool:
        if self._pending_command is None:
            return True
        try:
            result = await self.command_service.continue_command(
                self._pending_command,
                self._command_app,
                user_input,
            )
            return await self._render_command_result(self._pending_command, result)
        except Exception as e:
            print(f"  {C.RED}Command error: {e}{C.RESET}")
            self._pending_command = None
            return True

    async def _cmd_history(self, args: str) -> bool:
        """Show input history."""
        length = int(readline.get_current_history_length() or 0)
        if length == 0:
            print(f"  {C.GRAY}No history.{C.RESET}")
            return True
        print(f"  {C.BOLD}Input history:{C.RESET}")
        for i in range(1, min(length + 1, 21)):
            print(f"  {C.GRAY}{i:3d}  {readline.get_history_item(i)}{C.RESET}")
        if length > 20:
            print(f"  {C.GRAY}... ({length} total){C.RESET}")
        return True

    # ── Multi-line input ───────────────────────────────────────────────

    def _read_input(self) -> Optional[str]:
        """Read user input with multi-line support."""
        lines = []
        prompt = f"{C.CYAN}> {C.RESET}" if not lines else f"{C.CYAN}  {C.RESET}"

        try:
            while True:
                line = input(prompt)
                if line.endswith("\\"):
                    lines.append(line[:-1])
                    prompt = f"{C.CYAN}  {C.RESET}"
                else:
                    lines.append(line)
                    break
        except EOFError:
            return None
        except KeyboardInterrupt:
            print()
            return ""

        return "\n".join(lines)

    # ── Main loop ──────────────────────────────────────────────────────

    async def _process_message(
        self,
        text: str,
        collaboration_mode: Optional[CollaborationMode] = None,
        allowed_tools: Optional[set[str]] = None,
        model: Optional[str] = None,
        as_subagent: bool = False,
        subagent_type: Optional[str] = None,
        allow_writes: Optional[bool] = None,
    ):
        """Process a user message through the agent."""
        # Validate configuration
        if not self.model_client.api_key:
            print(f"  {C.RED}Error: No API key configured.{C.RESET}")
            print(f"  {C.GRAY}Set OPENAI_API_KEY or configure in ~/.codeflow/config.yaml{C.RESET}")
            return

        original_model = self.model_client.current_model
        original_settings_model = getattr(self.settings.model, "current_model", None)
        original_settings_endpoint = getattr(self.settings.model, "current_endpoint", None)
        if model:
            self.set_current_model(model)

        if not self.model_client.current_model:
            print(f"  {C.RED}Error: No model selected.{C.RESET}")
            print(f"  {C.GRAY}Use /model <model_id> to select a model.{C.RESET}")
            return

        self._thinking_started = False
        self._thinking_printed = False
        full_content = ""

        # Show immediate feedback
        print(f"  {C.GRAY}Thinking...{C.RESET}", end="", flush=True)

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
                    text,
                    **subagent_kwargs,
                )
                if full_content:
                    print(f"\r{' ' * 30}\r", end="", flush=True)
                    self._print_assistant_header()
                    sys.stdout.write(full_content)
                    sys.stdout.flush()
            else:
                async for chunk in self.agent.process(
                    text,
                    collaboration_mode=collaboration_mode,
                    allowed_tools=allowed_tools,
                ):
                    # Stream reasoning/thinking content
                    if chunk.reasoning_content:
                        if not self._thinking_printed:
                            self._thinking_printed = True
                            # Clear "Thinking..." and start thinking block
                            print(f"\r{' ' * 30}\r", end="", flush=True)
                            print(f"  {C.GRAY}╲ Thinking:{C.RESET}")
                        for line in chunk.reasoning_content.split("\n"):
                            print(f"  {C.GRAY}│ {line}{C.RESET}", flush=True)

                    # Stream main content
                    if chunk.content:
                        # Clear "Thinking..." if still showing
                        if not self._thinking_printed and not self._thinking_started:
                            print(f"\r{' ' * 30}\r", end="", flush=True)
                        self._print_assistant_header()
                        full_content += chunk.content
                        sys.stdout.write(chunk.content)
                        sys.stdout.flush()

            # Clear "Thinking..." if nothing was streamed (shouldn't happen, but safe)
            if not self._thinking_printed and not self._thinking_started:
                print(f"\r{' ' * 30}\r", end="", flush=True)

            # Final newlines
            if full_content or self._thinking_printed:
                print()
                print()

        except KeyboardInterrupt:
            self.agent.cancel()
            print(f"\r{' ' * 30}\r", end="", flush=True)
            print(f"\n  {C.YELLOW}操作已中断{C.RESET}\n")

        except asyncio.CancelledError:
            print(f"\r{' ' * 30}\r", end="", flush=True)
            print(f"\n  {C.YELLOW}操作已中断{C.RESET}\n")

        except Exception as e:
            # Clear "Thinking..." on error
            print(f"\r{' ' * 30}\r", end="", flush=True)
            print(f"\n  {C.RED}Error: {str(e)}{C.RESET}\n")
        finally:
            if model:
                self.settings.model.current_model = original_settings_model
                if original_settings_endpoint is not None:
                    self.settings.model.current_endpoint = original_settings_endpoint
                self.sync_model_client_from_settings()
                self.model_client.current_model = original_model

    async def run(self):
        """Run the REPL loop."""
        self.running = True
        self._print_banner()

        try:
            while self.running:
                try:
                    text = self._read_input()
                except KeyboardInterrupt:
                    print(f"\n  {C.GRAY}Use /quit or Ctrl+D to exit.{C.RESET}\n")
                    continue

                if text is None:
                    # EOF (Ctrl+D)
                    print(f"\n  {C.GRAY}Goodbye!{C.RESET}\n")
                    break

                text = text.strip()
                if not text:
                    continue

                if self._pending_command is not None and not text.startswith("/"):
                    should_continue = await self._handle_pending_command(text)
                    if not should_continue:
                        break
                    continue

                if self._is_command(text):
                    should_continue = await self._handle_command(text)
                    if not should_continue:
                        break
                else:
                    await self._process_message(text)

        finally:
            self.running = False
            self._save_history()
            stats = get_stats()
            stats.finish()
            report = stats.format_report()
            print(report, file=sys.stderr)
            await self.close()

    async def close(self):
        """Clean up resources."""
        await self.model_client.close()


async def run_repl(debug: bool = False):
    """Run the interactive REPL."""
    runner = ReplRunner(debug=debug)
    await runner.run()


@dataclass
class ReplCommandApp:
    runner: ReplRunner

    @property
    def settings(self):
        return self.runner.settings

    @property
    def model_client(self):
        return self.runner.model_client

    @property
    def tools(self):
        return self.runner.tools

    @property
    def agent(self):
        return self.runner.agent

    @property
    def command_registry(self):
        return self.runner.command_registry

    def set_current_model(self, model_id: str):
        self.runner.set_current_model(model_id)

    def action_clear_context(self):
        self.runner.action_clear_context()

    def exit(self):
        self.runner.exit()
