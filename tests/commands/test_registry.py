"""Tests for command registry"""

import pytest
from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.commands.registry import CommandRegistry


class MockCommand(BaseCommand):
    """Mock command for testing"""
    name = "mock"
    description = "A mock command"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(success=True, message=f"Executed with args: {ctx.args}")


class HelpCommand(BaseCommand):
    """Help command for testing"""
    name = "help"
    description = "Show help"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(success=True, message="Help text")


class HelloCommand(BaseCommand):
    """Hello command for testing"""
    name = "hello"
    description = "Say hello"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(success=True, message="Hello!")


def test_register_command():
    """Test command registration"""
    registry = CommandRegistry()
    cmd = MockCommand()
    registry.register(cmd)
    
    assert registry.get("mock") == cmd


def test_get_nonexistent_command():
    """Test getting non-existent command"""
    registry = CommandRegistry()
    
    assert registry.get("nonexistent") is None


def test_list_commands():
    """Test listing all commands"""
    registry = CommandRegistry()
    registry.register(MockCommand())
    
    commands = registry.list_commands()
    
    assert len(commands) == 1
    assert commands[0].name == "mock"


def test_parse_command():
    """Test command parsing"""
    registry = CommandRegistry()
    
    # Simple command
    name, args = registry.parse("/mock")
    assert name == "mock"
    assert args == []
    
    # Command with args
    name, args = registry.parse("/mock arg1 arg2")
    assert name == "mock"
    assert args == ["arg1", "arg2"]
    
    # Not a command
    name, args = registry.parse("hello world")
    assert name is None
    assert args == []


def test_is_command():
    """Test command detection"""
    registry = CommandRegistry()
    
    assert registry.is_command("/mock") is True
    assert registry.is_command("hello") is False


def test_fuzzy_match():
    """Test fuzzy matching of commands"""
    registry = CommandRegistry()
    registry.register(HelpCommand())
    registry.register(HelloCommand())
    registry.register(MockCommand())
    
    # Match 'hel' -> help and hello
    matches = registry.fuzzy_match("hel")
    assert len(matches) == 2
    names = [c.name for c in matches]
    assert "help" in names
    assert "hello" in names
    
    # Match 'he' -> help and hello
    matches = registry.fuzzy_match("he")
    assert len(matches) == 2
    
    # Match 'moc' -> mock
    matches = registry.fuzzy_match("moc")
    assert len(matches) == 1
    assert matches[0].name == "mock"
    
    # No match
    matches = registry.fuzzy_match("xyz")
    assert len(matches) == 0
    
    # Case insensitive
    matches = registry.fuzzy_match("HEL")
    assert len(matches) == 2


def test_format_command_list():
    """Test formatting command list"""
    registry = CommandRegistry()
    registry.register(HelpCommand())
    registry.register(MockCommand())
    
    # Format all commands
    output = registry.format_command_list()
    assert "/help" in output
    assert "/mock" in output
    assert "Show help" in output
    assert "A mock command" in output
    
    # Format specific commands
    output = registry.format_command_list([HelpCommand()])
    assert "/help" in output
    assert "/mock" not in output
