"""Tests for built-in commands"""

import pytest
from unittest.mock import MagicMock, AsyncMock

from codeflow.commands.base import CommandContext, CommandResult
from codeflow.commands.builtin import (
    HelpCommand, ClearCommand, AboutCommand,
    ToolsCommand, SkillsCommand, QuitCommand
)


@pytest.fixture
def mock_app():
    """Create mock app"""
    app = MagicMock()
    app.model_client = MagicMock()
    app.model_client.current_model = "gpt-4"
    app.agent = MagicMock()
    app.agent.list_skills = MagicMock(return_value=["skill1", "skill2"])
    app.tools = MagicMock()
    app.tools.list_names = MagicMock(return_value=["read_file", "write_file"])
    app.exit = MagicMock()
    app.action_clear_context = MagicMock()
    return app


def test_help_command():
    """Test help command"""
    cmd = HelpCommand()
    assert cmd.name == "help"
    assert "help" in cmd.description.lower()


@pytest.mark.asyncio
async def test_help_execute(mock_app):
    """Test help command execution"""
    cmd = HelpCommand()
    
    # Mock registry
    from codeflow.commands.registry import CommandRegistry
    registry = CommandRegistry()
    registry.register(cmd)
    mock_app.command_registry = registry
    
    ctx = CommandContext(app=mock_app, args=[], raw_input="/help")
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "Available commands" in result.message


@pytest.mark.asyncio
async def test_clear_command(mock_app):
    """Test clear command execution"""
    cmd = ClearCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/clear")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    mock_app.action_clear_context.assert_called_once()


@pytest.mark.asyncio
async def test_about_command(mock_app):
    """Test about command execution"""
    cmd = AboutCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/about")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "CodeFlow" in result.message


@pytest.mark.asyncio
async def test_tools_command(mock_app):
    """Test tools command execution"""
    cmd = ToolsCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/tools")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "read_file" in result.message


@pytest.mark.asyncio
async def test_skills_command(mock_app):
    """Test skills command execution"""
    cmd = SkillsCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/skills")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "skill1" in result.message


@pytest.mark.asyncio
async def test_quit_command(mock_app):
    """Test quit command execution"""
    cmd = QuitCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/quit")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    mock_app.exit.assert_called_once()
