"""Command registry for managing slash commands"""

from typing import Optional
from codeflow.commands.base import BaseCommand


class CommandRegistry:
    """Registry for slash commands"""
    
    def __init__(self):
        self._commands: dict[str, BaseCommand] = {}
    
    def register(self, command: BaseCommand) -> None:
        """Register a command"""
        self._commands[command.name] = command
    
    def get(self, name: str) -> Optional[BaseCommand]:
        """Get a command by name"""
        return self._commands.get(name)
    
    def list_commands(self) -> list[BaseCommand]:
        """List all registered commands"""
        return list(self._commands.values())
    
    def fuzzy_match(self, prefix: str) -> list[BaseCommand]:
        """Find commands matching a prefix (fuzzy matching)
        
        Args:
            prefix: The prefix to match against command names
            
        Returns:
            List of matching commands sorted by name
        """
        prefix = prefix.lower()
        matches = []
        for cmd in self._commands.values():
            if cmd.name.lower().startswith(prefix):
                matches.append(cmd)
        return sorted(matches, key=lambda c: c.name)
    
    def format_command_list(self, commands: Optional[list[BaseCommand]] = None) -> str:
        """Format a list of commands for display
        
        Args:
            commands: Commands to format, or None for all commands
            
        Returns:
            Formatted string with command names and descriptions
        """
        if commands is None:
            commands = self.list_commands()
        
        lines = []
        for cmd in sorted(commands, key=lambda c: c.name):
            lines.append(f"  /{cmd.name} - {cmd.description}")
        return "\n".join(lines)
    
    def parse(self, text: str) -> tuple[Optional[str], list[str]]:
        """Parse command text into name and args
        
        Returns:
            (command_name, args) or (None, []) if not a command
        """
        text = text.strip()
        if not text.startswith("/"):
            return None, []
        
        parts = text[1:].split()
        if not parts:
            return None, []
        
        name = parts[0]
        args = parts[1:]
        return name, args
    
    def is_command(self, text: str) -> bool:
        """Check if text is a command"""
        return text.strip().startswith("/")
