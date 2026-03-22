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
