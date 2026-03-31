"""Built-in slash commands"""

import sys
import platform

from codeflow import __version__
from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.stats import get_stats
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
            # We use the tool's execution logic to get the same formatted output
            from codeflow.tools.skills import ActivateSkillTool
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
                del self._pending_state[session_id]
                return CommandResult(
                    success=True,
                    require_input=True,
                    prompt="\n".join(lines)
                )
            except Exception:
                del self._pending_state[session_id]
                return CommandResult(
                    success=True,
                    require_input=True,
                    prompt="Enter model ID:"
                )
        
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
        
        if subcommand == "list":
            sessions = ctx.app.session_manager.list_sessions()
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
            ctx.app.session_manager.save_session(title=name)
            return CommandResult(success=True, message=f"Session saved" + (f" as {name}" if name else ""))
        
        elif subcommand == "resume":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /chat resume <name>")
            name = ctx.args[1]
            if ctx.app.resume_session(name):
                return CommandResult(success=True, message=f"Session resumed: {name}")
            return CommandResult(success=True, message=f"Session not found: {name}")
        
        elif subcommand == "delete":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /chat delete <name>")
            name = ctx.args[1]
            if ctx.app.session_manager.delete_session(name):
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
        context = app.agent.context
        settings = app.settings

        # Basic stats
        total_tokens = context.count_rendered_tokens()
        max_tokens = settings.get_max_context_tokens()
        usage_percent = (total_tokens / max_tokens * 100) if max_tokens > 0 else 0

        basic = {
            "total_tokens": total_tokens,
            "max_tokens": max_tokens,
            "usage_percent": usage_percent,
            "model": app.agent.model_client.current_model,
            "needs_compress": context.should_compress(),
            "needs_warn": context.should_warn_compression(),
        }

        # Layer details
        layers = {
            "system": {
                "tokens": context.system_layer.count_tokens(),
                "items": 1,  # System prompt is always 1 item
                "description": "System prompt",
            },
            "project_docs": {
                "tokens": context.project_docs_layer.count_tokens(),
                "items": len(context.project_docs_layer.docs),
                "description": "Project docs",
            },
            "project": {
                "tokens": context.project_layer.count_tokens(),
                "items": len(context.project_layer.files),
                "description": "File context",
            },
            "conversation": {
                "tokens": context.conversation_layer.count_tokens(),
                "items": len(context.conversation_layer.messages),
                "description": "Messages",
            },
        }

        # Budget allocation
        budget = {
            "system_priority": True,
            "project_percent": 30,
            "conversation_percent": 70,
        }

        # Files list
        files = []
        for path, file_ctx in context.project_layer.files.items():
            file_tokens = len(context.system_layer._encoder.encode(file_ctx.to_context_string()))
            files.append({
                "path": path,
                "tokens": file_tokens,
            })

        # Message summary
        messages = {"user": 0, "assistant": 0, "tool": 0, "total": 0}
        for msg in context.conversation_layer.messages:
            messages[msg.role] = messages.get(msg.role, 0) + 1
            messages["total"] += 1

        return {
            "basic": basic,
            "layers": layers,
            "budget": budget,
            "files": files,
            "messages": messages,
        }

    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the stats command"""
        from codeflow.tui.screens.stats import StatsScreen

        stats_data = self._collect_stats(ctx.app)
        ctx.app.push_screen(StatsScreen(stats_data))

        return CommandResult(success=True, message="Opening stats...")


class InitCommand(BaseCommand):
    """Initialize project with AGENTS.md documentation"""
    
    name = "init"
    description = "Generate AGENTS.md and project documentation"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the init command by activating project-initialization skill"""
        try:
            # Get chat widget for status display
            from codeflow.tui.widgets.chat import ChatWidget
            from codeflow.tui.widgets.input import InputContainer
            chat = ctx.app.query_one("#chat-panel", ChatWidget)
            input_container = ctx.app.query_one("#input-container", InputContainer)
            status_bar = input_container.get_status_bar()
            
            # Add initial message and update status
            chat.add_message("system", "🚀 Project initialization started...")
            status_bar.update_status("thinking")
            status_bar.update_operation("分析项目中...")
            
            # Activate the project-initialization skill
            # Note: streaming and tool calls will be handled by app callbacks
            tool = ActivateSkillTool(ctx.app.agent)
            
            # Pass working directory as input
            working_dir = "."  # Use current directory
            result = await tool.execute(
                "project-initialization",
                f"Initialize project documentation for: {working_dir}"
            )
            
            # Finalize status
            status_bar.stop()
            
            return CommandResult(
                success=True,
                message=result
            )
        except Exception as e:
            # Ensure status bar is stopped on error
            try:
                from codeflow.tui.widgets.input import InputContainer
                input_container = ctx.app.query_one("#input-container", InputContainer)
                status_bar = input_container.get_status_bar()
                status_bar.stop()
            except:
                pass
            return CommandResult(
                success=False,
                message=f"❌ Failed to initialize project: {e}"
            )
