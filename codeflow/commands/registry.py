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
