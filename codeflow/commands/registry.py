"""Command registry for managing slash commands."""

import shlex
from typing import Optional

from codeflow.commands.base import BaseCommand


class CommandRegistry:
    """Registry for slash commands"""
    
    def __init__(self):
        self._commands: dict[str, BaseCommand] = {}
        self._aliases: dict[str, str] = {}
    
    def register(self, command: BaseCommand) -> None:
        """Register a command"""
        name = command.name.lower()
        self._commands[name] = command
        for alias in command.spec.aliases:
            self._aliases[alias.lower()] = name
    
    def get(self, name: str) -> Optional[BaseCommand]:
        """Get a command by name"""
        key = self.resolve_name(name)
        return self._commands.get(key) if key else None

    def resolve_name(self, name: str) -> Optional[str]:
        """Resolve a command name or alias to its canonical command name."""
        key = name.lower()
        if key in self._commands:
            return key
        return self._aliases.get(key)
    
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
        prefix = prefix.lower().lstrip("/")
        matches = []
        for cmd in self._commands.values():
            spec = cmd.spec
            searchable = [spec.name, *spec.aliases]
            if any(value.lower().startswith(prefix) for value in searchable):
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
            spec = cmd.spec
            alias_text = f" ({', '.join(spec.aliases)})" if spec.aliases else ""
            hint = f" {spec.argument_hint}" if spec.argument_hint else ""
            category = f"[{spec.category}] " if spec.category else ""
            lines.append(f"  {category}/{spec.name}{hint}{alias_text} - {spec.description}")
        return "\n".join(lines)
    
    def parse(self, text: str) -> tuple[Optional[str], list[str]]:
        """Parse command text into name and args
        
        Returns:
            (command_name, args) or (None, []) if not a command
        """
        text = text.strip()
        if not text.startswith("/"):
            return None, []

        try:
            parts = shlex.split(text[1:])
        except ValueError:
            parts = text[1:].split()
        if not parts:
            return None, []
        
        name = parts[0]
        args = parts[1:]
        return name, args
    
    def is_command(self, text: str) -> bool:
        """Check if text is a command"""
        return text.strip().startswith("/")
