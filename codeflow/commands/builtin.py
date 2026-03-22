"""Built-in slash commands"""

import sys
import platform

from codeflow import __version__
from codeflow.commands.base import BaseCommand, CommandContext, CommandResult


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
        # TODO: Implement compression
        return CommandResult(success=True, message="Compress not yet implemented")
