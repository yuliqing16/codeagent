"""Interactive headless REPL mode for terminal direct invocation"""

import asyncio
import json
import readline
import sys
import time
from typing import Optional

from codeflow import __version__
from codeflow.config import load_settings
from codeflow.model.client import OpenAIClient
from codeflow.agent.core import Agent
from codeflow.tools.registry import ToolRegistry
from codeflow.tools.file_ops import ReadTool, WriteTool, LSTool
from codeflow.tools.shell import BashTool
from codeflow.tools.search import GlobTool, GrepTool
from codeflow.tools.web import WebFetchTool, WebSearchTool
from codeflow.tools.todo import TodoWriteTool
from codeflow.skills.loader import SkillLoader
from codeflow import debug as debug_module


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
        self._init_model_client()
        self._init_tools()
        self._init_agent()
        self._setup_readline()
        self._thinking_started = False

    def _init_model_client(self):
        """Initialize model client."""
        self.model_client = OpenAIClient(
            base_url=self.settings.model.base_url,
            api_key=self.settings.model.api_key,
        )
        self.model_client.current_model = self.settings.model.current_model

    def _init_tools(self):
        """Initialize tool registry."""
        self.tools = ToolRegistry()

        # File operations
        self.tools.register(ReadTool())
        self.tools.register(WriteTool())
        self.tools.register(LSTool())

        # Shell execution
        self.tools.register(BashTool(
            timeout=self.settings.tools.shell.timeout,
            blocked_commands=self.settings.tools.shell.blocked_commands,
        ))

        # Search tools
        self.tools.register(GlobTool())
        self.tools.register(GrepTool())

        # Web tools
        self.tools.register(WebFetchTool())
        self.tools.register(WebSearchTool())

        # Task management
        self.tools.register(TodoWriteTool())

    def _init_agent(self):
        """Initialize agent."""
        self.agent = Agent(
            model_client=self.model_client,
            tools=self.tools,
            skills=SkillLoader(),
            on_stream=self._on_stream,
            on_tool_start=self._on_tool_start,
            on_tool_end=self._on_tool_end,
        )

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
        parts = text[1:].strip().split(None, 1)
        if not parts:
            return True

        cmd = parts[0].lower()
        args = parts[1] if len(parts) > 1 else ""

        commands = {
            "help": self._cmd_help,
            "quit": self._cmd_quit,
            "exit": self._cmd_quit,
            "q": self._cmd_quit,
            "clear": self._cmd_clear,
            "tools": self._cmd_tools,
            "skills": self._cmd_skills,
            "model": self._cmd_model,
            "about": self._cmd_about,
            "history": self._cmd_history,
        }

        handler = commands.get(cmd)
        if handler:
            return await handler(args)

        # Fuzzy match
        matches = [c for c in commands if c.startswith(cmd)]
        if len(matches) == 1:
            return await commands[matches[0]](args)
        elif matches:
            print(f"  {C.GRAY}Did you mean: {', '.join('/' + m for m in matches)}?{C.RESET}")
        else:
            print(f"  {C.RED}Unknown command: /{cmd}{C.RESET}")
            print(f"  {C.GRAY}Type /help for available commands.{C.RESET}")

        return True

    async def _cmd_help(self, args: str) -> bool:
        """Show help."""
        print(f"  {C.BOLD}Available commands:{C.RESET}")
        print(f"  {C.CYAN}/help{C.RESET}      Show this help")
        print(f"  {C.CYAN}/quit{C.RESET}      Exit REPL (or Ctrl+D)")
        print(f"  {C.CYAN}/clear{C.RESET}     Clear conversation context")
        print(f"  {C.CYAN}/tools{C.RESET}     List available tools")
        print(f"  {C.CYAN}/skills{C.RESET}    List available skills")
        print(f"  {C.CYAN}/model [id]{C.RESET} Show or set current model")
        print(f"  {C.CYAN}/about{C.RESET}     System information")
        print(f"  {C.CYAN}/history{C.RESET}   Show input history")
        return True

    async def _cmd_quit(self, args: str) -> bool:
        """Exit REPL."""
        print(f"\n  {C.GRAY}Goodbye!{C.RESET}\n")
        return False

    async def _cmd_clear(self, args: str) -> bool:
        """Clear context."""
        self.agent.context.clear()
        print(f"  {C.GREEN}Context cleared.{C.RESET}")
        return True

    async def _cmd_tools(self, args: str) -> bool:
        """List tools."""
        tools = self.tools.list_names()
        if tools:
            print(f"  {C.BOLD}Available tools:{C.RESET}")
            for tool in tools:
                print(f"  {C.GRAY}- {tool}{C.RESET}")
        else:
            print(f"  {C.GRAY}No tools available.{C.RESET}")
        return True

    async def _cmd_skills(self, args: str) -> bool:
        """List skills."""
        skills = self.agent.list_skills()
        if skills:
            print(f"  {C.BOLD}Available skills:{C.RESET}")
            for skill in skills:
                print(f"  {C.GRAY}- {skill}{C.RESET}")
        else:
            print(f"  {C.GRAY}No skills available.{C.RESET}")
        return True

    async def _cmd_model(self, args: str) -> bool:
        """Show or set model."""
        if args:
            self.model_client.current_model = args
            self.settings.model.current_model = args
            print(f"  {C.GREEN}Model set to: {args}{C.RESET}")
        else:
            model = self.model_client.current_model or "not set"
            print(f"  Current model: {C.BOLD}{model}{C.RESET}")
            print(f"  {C.GRAY}Use /model <model_id> to change.{C.RESET}")
        return True

    async def _cmd_about(self, args: str) -> bool:
        """Show system info."""
        import platform
        print(f"  CodeFlow v{__version__}")
        print(f"  Python {sys.version.split()[0]}")
        print(f"  Platform: {platform.system()} {platform.release()}")
        model = self.model_client.current_model or "not set"
        print(f"  Model: {model}")
        return True

    async def _cmd_history(self, args: str) -> bool:
        """Show input history."""
        length = readline.get_current_history_length()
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

    async def _process_message(self, text: str):
        """Process a user message through the agent."""
        # Validate configuration
        if not self.model_client.api_key:
            print(f"  {C.RED}Error: No API key configured.{C.RESET}")
            print(f"  {C.GRAY}Set OPENAI_API_KEY or configure in ~/.codeflow/config.yaml{C.RESET}")
            return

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
            async for chunk in self.agent.process(text):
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

                if self._is_command(text):
                    should_continue = await self._handle_command(text)
                    if not should_continue:
                        break
                else:
                    await self._process_message(text)

        finally:
            self.running = False
            self._save_history()
            await self.close()

    async def close(self):
        """Clean up resources."""
        await self.model_client.close()


async def run_repl(debug: bool = False):
    """Run the interactive REPL."""
    runner = ReplRunner(debug=debug)
    await runner.run()
