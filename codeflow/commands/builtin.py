"""Built-in slash commands"""

import sys
import platform
from pathlib import Path

from codeflow import __version__
from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.eval.runner import (
    format_eval_report,
    load_eval_tasks,
    run_eval_tasks,
    write_eval_report,
)
from codeflow.stats import get_stats
from codeflow.stats_context import collect_stats_data
from codeflow.tools.skills import ActivateSkillTool


class HelpCommand(BaseCommand):
    """Show help for available commands"""
    
    name = "help"
    description = "Show help for available commands"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        commands = ctx.app.command_registry.list_commands()
        lines = ["Available commands:"]
        for cmd in sorted(commands, key=lambda c: c.name):
            lines.append(f"  /{cmd.name} - {cmd.description}")
        return CommandResult(success=True, message="\n".join(lines))


class ClearCommand(BaseCommand):
    """Clear conversation context"""
    
    name = "clear"
    description = "Clear conversation context"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        ctx.app.action_clear_context()
        return CommandResult(success=True, message="Context cleared")


class AboutCommand(BaseCommand):
    """Show system information"""
    
    name = "about"
    description = "Show system information"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        info = [
            f"CodeFlow v{__version__}",
            f"Python {sys.version.split()[0]}",
            f"Platform: {platform.system()} {platform.release()}",
            f"Model: {ctx.app.model_client.current_model or 'Not selected'}",
        ]
        return CommandResult(success=True, message="\n".join(info))


class ToolsCommand(BaseCommand):
    """List available tools"""
    
    name = "tools"
    description = "List available tools"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        tools = ctx.app.tools.list_names()
        if tools:
            lines = ["Available tools:"]
            for tool in tools:
                lines.append(f"  - {tool}")
            return CommandResult(success=True, message="\n".join(lines))
        return CommandResult(success=True, message="No tools available")


class VerifyCommand(BaseCommand):
    """Run project verification."""

    name = "verify"
    description = "Run verification command or auto-detected tests"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        tool = ctx.app.tools.get("Verify")
        if tool is None:
            return CommandResult(success=False, message="Verify tool is not available")
        command = " ".join(ctx.args).strip() or None
        result = await tool.execute(command=command)
        return CommandResult(success=not result.startswith("Verification: error"), message=result)


class DiffCommand(BaseCommand):
    """Show CodeFlow-tracked changes."""

    name = "diff"
    description = "Show tracked file changes"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        tool = ctx.app.tools.get("Diff")
        if tool is None:
            return CommandResult(success=False, message="Diff tool is not available")
        file_path = ctx.args[0] if ctx.args else None
        result = await tool.execute(file_path=file_path)
        return CommandResult(success=not result.startswith("Error:"), message=result)


class FormatCommand(BaseCommand):
    """Format a source file."""

    name = "format"
    description = "Format a source file"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /format <absolute-file-path>")
        tool = ctx.app.tools.get("Format")
        if tool is None:
            return CommandResult(success=False, message="Format tool is not available")
        result = await tool.execute(file_path=ctx.args[0])
        return CommandResult(success=not result.startswith("Error:"), message=result)


class RevertCommand(BaseCommand):
    """Revert CodeFlow-tracked changes."""

    name = "revert"
    description = "Revert a file to CodeFlow's session snapshot"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /revert <absolute-file-path>")
        tool = ctx.app.tools.get("RevertOwnChanges")
        if tool is None:
            return CommandResult(success=False, message="RevertOwnChanges tool is not available")
        result = await tool.execute(file_path=ctx.args[0])
        return CommandResult(success=not result.startswith("Error:"), message=result)


class EvalCommand(BaseCommand):
    """Run a CodeFlow eval task file."""

    name = "eval"
    description = "Run eval tasks from a JSON or JSONL file"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /eval <tasks.jsonl|tasks.json>")
        args = list(ctx.args)
        report_path: Path | None = None
        if "--report" in args:
            index = args.index("--report")
            if index + 1 >= len(args):
                return CommandResult(success=False, message="Usage: /eval <tasks-file> --report <report.md>")
            report_path = Path(args[index + 1])
            del args[index : index + 2]
        task_path = Path(args[0])
        try:
            tasks = load_eval_tasks(task_path)
            results = await run_eval_tasks(tasks, agent_factory=lambda task: ctx.app.agent)
            report = format_eval_report(results)
            if report_path is not None:
                write_eval_report(report_path, results)
                report = f"{report}\n\nReport: {report_path}"
            return CommandResult(success=all(result.success for result in results), message=report)
        except Exception as exc:
            return CommandResult(success=False, message=f"Eval failed: {exc}")


class MonitorCommand(BaseCommand):
    """Control background shell tasks."""

    name = "monitor"
    description = "List, read, or stop background tasks"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        tool = ctx.app.tools.get("Monitor")
        if tool is None:
            return CommandResult(success=False, message="Monitor tool is not available")
        if not ctx.args:
            return CommandResult(
                success=True,
                message="Usage: /monitor <list|read|stop> [task_id] [lines|signal]",
            )
        action = ctx.args[0]
        if action == "list":
            result = await tool.execute(action="list")
        elif action == "read":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /monitor read <task_id> [lines]")
            lines = int(ctx.args[2]) if len(ctx.args) >= 3 and ctx.args[2].isdigit() else 50
            result = await tool.execute(action="read", task_id=ctx.args[1], lines=lines)
        elif action == "stop":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /monitor stop <task_id> [SIGTERM|SIGINT|SIGKILL]")
            signal = ctx.args[2] if len(ctx.args) >= 3 else "SIGTERM"
            result = await tool.execute(action="stop", task_id=ctx.args[1], signal=signal)
        else:
            return CommandResult(success=True, message=f"Unknown monitor action: {action}")
        return CommandResult(success=not result.startswith("Error:"), message=result)


class SkillsCommand(BaseCommand):
    """List available skills"""
    
    name = "skills"
    description = "List available skills"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        skills = ctx.app.agent.list_skills()
        if skills:
            lines = ["Available skills:"]
            for skill in skills:
                lines.append(f"  - {skill}")
            return CommandResult(success=True, message="\n".join(lines))
        return CommandResult(success=True, message="No skills available")


class SkillCommand(BaseCommand):
    """Manually activate a skill"""
    
    name = "skill"
    description = "Activate a specific skill (e.g. /skill code-review [input])"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /skill <name> [input]")
        
        name = ctx.args[0]
        input_text = " ".join(ctx.args[1:]) if len(ctx.args) > 1 else ""
        
        try:
            tool = ActivateSkillTool(ctx.app.agent)
            result = await tool.execute(name, input_text)
            return CommandResult(success=True, message=result)
        except Exception as e:
            return CommandResult(success=False, message=f"Error activating skill: {e}")


class QuitCommand(BaseCommand):
    """Exit the application"""

    name = "quit"
    description = "Exit the application"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        ctx.app.exit()
        return CommandResult(success=True, message="Goodbye!")


class ExportCommand(BaseCommand):
    """Export conversation"""
    
    name = "export"
    description = "Export conversation history"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        # TODO: Implement export
        return CommandResult(success=True, message="Export not yet implemented")


class CompressCommand(BaseCommand):
    """Compress conversation context"""
    
    name = "compress"
    description = "Compress conversation context"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        context = ctx.app.agent.context
        client = ctx.app.agent.model_client
        
        current_tokens = context.count_rendered_tokens()
        max_tokens = ctx.app.settings.get_max_context_tokens()
        
        if current_tokens < max_tokens * 0.5:
            return CommandResult(
                success=True,
                message=f"Context usage is low ({current_tokens}/{max_tokens} tokens). Compression not needed."
            )
        
        try:
            summary = await context.auto_compress(client)
            if not summary:
                return CommandResult(
                    success=True,
                    message="Nothing to compress (too few messages)."
                )
            
            new_tokens = context.count_rendered_tokens()
            saved = current_tokens - new_tokens
            
            return CommandResult(
                success=True,
                message=f"Context compressed. Saved ~{saved} tokens.\n\nSummary:\n{summary[:500]}{'...' if len(summary) > 500 else ''}"
            )
        except Exception as e:
            return CommandResult(
                success=False,
                message=f"Compression failed: {e}"
            )


class ModelCommand(BaseCommand):
    """Select or change the current model"""
    
    name = "model"
    description = "Select AI model"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        # If model ID provided as argument, use it directly
        if ctx.args:
            model_id = ctx.args[0]
            if hasattr(ctx.app, "set_current_model"):
                ctx.app.set_current_model(model_id)
            else:
                ctx.app.model_client.current_model = model_id
            return CommandResult(success=True, message=f"Model set to: {model_id}")
        
        # Otherwise, fetch models from API
        try:
            models = await ctx.app.model_client.list_models()
            if not models:
                return CommandResult(
                    success=True,
                    message="No models available. Use /model <model_id> to set manually."
                )
            
            lines = ["Available models:"]
            for i, m in enumerate(models[:20], 1):  # Limit to 20
                lines.append(f"  {i}. {m.id}")
            
            lines.append("")
            lines.append("Use /model <model_id> to select a model")
            
            return CommandResult(success=True, message="\n".join(lines))
        except Exception as e:
            return CommandResult(
                success=True,
                message=f"Could not fetch models: {e}\nUse /model <model_id> to set manually."
            )


class AuthCommand(BaseCommand):
    """Configure API authentication"""
    
    name = "auth"
    description = "Configure API authentication (key, base URL, model)"
    
    def __init__(self):
        self._pending_state: dict = {}
        self._pending_models: dict = {}
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        app = ctx.app
        session_id = id(app)
        
        # Check if we're in a multi-step flow
        state = self._pending_state.get(session_id)
        
        if state is None:
            # Start new auth flow
            self._pending_state[session_id] = "api_key"
            current_key = app.settings.model.api_key
            masked = self._mask_key(current_key) if current_key else "not set"
            return CommandResult(
                success=True,
                require_input=True,
                prompt=f"Enter API Key (current: {masked}):"
            )
        
        # Handle input based on current state
        user_input = ctx.raw_input
        settings = app.settings
        
        if state == "api_key":
            settings.model.api_key = user_input
            app.model_client.api_key = user_input
            self._pending_state[session_id] = "base_url"
            return CommandResult(
                success=True,
                require_input=True,
                prompt=f"Enter Base URL (current: {settings.model.base_url}):"
            )
        
        elif state == "base_url":
            settings.model.base_url = user_input.rstrip("/")
            app.model_client.base_url = settings.model.base_url
            self._pending_state[session_id] = "model"
            
            # Try to fetch models
            try:
                models = await app.model_client.list_models()
                lines = ["Select model:"]
                for i, m in enumerate(models[:10], 1):
                    lines.append(f"  {i}. {m.id}")
                lines.append("  Or enter model ID directly")
                self._pending_models[session_id] = [m.id for m in models]
                return CommandResult(
                    success=True,
                    require_input=True,
                    prompt="\n".join(lines)
                )
            except Exception:
                return CommandResult(
                    success=True,
                    require_input=True,
                    prompt="Enter model ID:"
                )

        elif state == "model":
            selected = user_input.strip()
            model_options = self._pending_models.pop(session_id, [])
            if selected.isdigit():
                index = int(selected) - 1
                if 0 <= index < len(model_options):
                    selected = model_options[index]

            app.set_current_model(selected)
            if session_id in self._pending_state:
                del self._pending_state[session_id]
            return CommandResult(success=True, message=f"Authentication configured for model: {selected}")
        
        return CommandResult(success=True, message="Auth configuration cancelled")
    
    def _mask_key(self, key: str) -> str:
        """Mask API key for display"""
        if len(key) <= 8:
            return "****"
        return key[:4] + "****" + key[-4:]


class ChatCommand(BaseCommand):
    """Manage conversation sessions"""
    
    name = "chat"
    description = "Manage conversation sessions (save, list, resume, delete)"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(
                success=True,
                message="Usage: /chat <save|list|resume|delete> [name]"
            )
        
        subcommand = ctx.args[0]
        
        sm = getattr(ctx.app, "session_manager", None)
        if sm is None:
            return CommandResult(
                success=True,
                message="Session manager not available in this mode."
            )
        
        if subcommand == "list":
            sessions = sm.list_sessions()
            if not sessions:
                return CommandResult(success=True, message="No saved sessions")
            
            lines = ["Saved sessions:"]
            for s in sessions:
                session_id = s["id"] if isinstance(s, dict) else s.id
                model = s.get("model", "") if isinstance(s, dict) else s.model
                title = s.get("title", "") if isinstance(s, dict) else getattr(s, "title", "")
                suffix = f" - {title}" if title else ""
                lines.append(f"  - {session_id} ({model}){suffix}")
            return CommandResult(success=True, message="\n".join(lines))
        
        elif subcommand == "save":
            name = ctx.args[1] if len(ctx.args) > 1 else None
            sm.save_session(title=name)
            return CommandResult(success=True, message=f"Session saved" + (f" as {name}" if name else ""))
        
        elif subcommand == "resume":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /chat resume <name>")
            name = ctx.args[1]
            resume = getattr(ctx.app, "resume_session", None)
            if resume and resume(name):
                return CommandResult(success=True, message=f"Session resumed: {name}")
            return CommandResult(success=True, message=f"Session not found: {name}")
        
        elif subcommand == "delete":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /chat delete <name>")
            name = ctx.args[1]
            if sm.delete_session(name):
                return CommandResult(success=True, message=f"Session deleted: {name}")
            return CommandResult(success=True, message=f"Session not found: {name}")
        
        else:
            return CommandResult(
                success=True,
                message=f"Unknown subcommand: {subcommand}. Use save, list, resume, or delete."
            )


class StatsCommand(BaseCommand):
    """Show context statistics"""

    name = "stats"
    description = "Show context usage statistics"

    def _collect_stats(self, app) -> dict:
        """Collect all context statistics"""
        return collect_stats_data(app)

    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the stats command"""
        stats_data = self._collect_stats(ctx.app)
        if hasattr(ctx.app, "push_screen"):
            from codeflow.tui.screens.stats import StatsScreen

            ctx.app.push_screen(StatsScreen(stats_data))
            return CommandResult(success=True, message="Opening stats...")

        basic = stats_data["basic"]
        messages = stats_data["messages"]
        lines = [
            "Session Statistics",
            f"  Model: {basic['model']}",
            f"  Context: {basic['total_tokens']} / {basic['max_tokens']}",
            f"  Files: {stats_data['layers']['project']['items']}",
            f"  Messages: {messages['total']} (user {messages['user']}, assistant {messages['assistant']}, tool {messages['tool']})",
        ]
        return CommandResult(success=True, message="\n".join(lines))


class InitCommand(BaseCommand):
    """Initialize project with AGENTS.md documentation"""
    
    name = "init"
    description = "Generate AGENTS.md and project documentation"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        status_bar = None
        try:
            has_tui = hasattr(ctx.app, "query_one")
            
            if has_tui:
                from codeflow.tui.widgets.chat import ChatWidget
                from codeflow.tui.widgets.input import InputContainer
                chat = ctx.app.query_one("#chat-panel", ChatWidget)
                input_container = ctx.app.query_one("#input-container", InputContainer)
                status_bar = input_container.get_status_bar()
                
                chat.add_message("system", "🚀 Project initialization started...")
                status_bar.update_status("thinking")
                status_bar.update_operation("Analyzing project...")
            
            tool = ActivateSkillTool(ctx.app.agent)
            working_dir = "."
            result = await tool.execute(
                "project-initialization",
                f"Initialize project documentation for: {working_dir}"
            )
            
            if status_bar:
                status_bar.stop()
            
            return CommandResult(success=True, message=result)
        except Exception as e:
            if status_bar:
                status_bar.stop()
            return CommandResult(
                success=False,
                message=f"Failed to initialize project: {e}"
            )
