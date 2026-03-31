"""Tests for built-in commands"""

import pytest
from unittest.mock import MagicMock, AsyncMock

from codeflow.commands.base import CommandContext, CommandResult
from codeflow.commands.builtin import (
    HelpCommand, ClearCommand, AboutCommand,
    ToolsCommand, SkillsCommand, QuitCommand,
    ModelCommand, AuthCommand, ChatCommand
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
    app.set_current_model = MagicMock()
    app.resume_session = MagicMock(return_value=True)
    app.settings = MagicMock()
    app.settings.model.current_model = "gpt-4"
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


# ModelCommand tests
@pytest.mark.asyncio
async def test_model_command_with_api(mock_app):
    """Test model command with API model list"""
    cmd = ModelCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/model")
    
    # Mock list_models
    mock_app.model_client.list_models = AsyncMock(return_value=[
        MagicMock(id="gpt-4", owned_by="openai"),
        MagicMock(id="gpt-3.5-turbo", owned_by="openai"),
    ])
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "gpt-4" in result.message


@pytest.mark.asyncio
async def test_model_command_with_args(mock_app):
    """Test model command with model ID argument"""
    cmd = ModelCommand()
    ctx = CommandContext(app=mock_app, args=["gpt-4o"], raw_input="/model gpt-4o")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "gpt-4o" in result.message
    mock_app.set_current_model.assert_called_once_with("gpt-4o")


@pytest.mark.asyncio
async def test_model_command_no_models(mock_app):
    """Test model command when no models available"""
    cmd = ModelCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/model")
    
    mock_app.model_client.list_models = AsyncMock(return_value=[])
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "No models available" in result.message


@pytest.mark.asyncio
async def test_model_command_api_error(mock_app):
    """Test model command when API fails"""
    cmd = ModelCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/model")
    
    mock_app.model_client.list_models = AsyncMock(side_effect=Exception("Connection failed"))
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "Could not fetch models" in result.message


# AuthCommand tests
@pytest.mark.asyncio
async def test_auth_command_start(mock_app):
    """Test auth command initial prompt"""
    cmd = AuthCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/auth")
    
    # Mock settings
    mock_app.settings = MagicMock()
    mock_app.settings.model.api_key = "test-key-12345"
    
    result = await cmd.execute(ctx)
    
    assert result.require_input is True
    assert "API Key" in result.prompt


@pytest.mark.asyncio
async def test_auth_command_no_key(mock_app):
    """Test auth command when no key set"""
    cmd = AuthCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/auth")
    
    mock_app.settings = MagicMock()
    mock_app.settings.model.api_key = None
    
    result = await cmd.execute(ctx)
    
    assert result.require_input is True
    assert "not set" in result.prompt


@pytest.mark.asyncio
async def test_auth_command_completes_three_step_flow(mock_app):
    cmd = AuthCommand()
    mock_app.settings.model.api_key = "old-key"
    mock_app.settings.model.base_url = "https://old.example.com"
    mock_app.model_client.list_models = AsyncMock(return_value=[MagicMock(id="gpt-4o")])

    start = await cmd.execute(CommandContext(app=mock_app, args=[], raw_input="/auth"))
    step2 = await cmd.execute(CommandContext(app=mock_app, args=[], raw_input="new-key"))
    step3 = await cmd.execute(CommandContext(app=mock_app, args=[], raw_input="https://api.example.com/v1"))
    finish = await cmd.execute(CommandContext(app=mock_app, args=[], raw_input="gpt-4o"))

    assert start.require_input is True
    assert step2.require_input is True
    assert "Base URL" in step2.prompt
    assert step3.require_input is True
    assert "model" in step3.prompt.lower()
    assert finish.require_input is False
    assert finish.success is True
    assert "configured" in finish.message.lower()
    assert mock_app.settings.model.api_key == "new-key"
    assert mock_app.settings.model.base_url == "https://api.example.com/v1"
    mock_app.set_current_model.assert_called_once_with("gpt-4o")


# ChatCommand tests
@pytest.mark.asyncio
async def test_chat_list_command(mock_app):
    """Test chat list subcommand"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=["list"], raw_input="/chat list")
    
    mock_app.session_manager = MagicMock()
    mock_app.session_manager.list_sessions = MagicMock(return_value=[
        {"id": "s1", "model": "gpt-4", "title": "First chat"}
    ])
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "s1" in result.message
    assert "First chat" in result.message


@pytest.mark.asyncio
async def test_chat_save_command(mock_app):
    """Test chat save subcommand"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=["save", "test-session"], raw_input="/chat save test-session")
    
    mock_app.session_manager = MagicMock()
    mock_app.session_manager.save_session = MagicMock()
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    mock_app.session_manager.save_session.assert_called_once_with(title="test-session")


@pytest.mark.asyncio
async def test_chat_list_empty(mock_app):
    """Test chat list when no sessions"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=["list"], raw_input="/chat list")
    
    mock_app.session_manager = MagicMock()
    mock_app.session_manager.list_sessions = MagicMock(return_value=[])
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "No saved sessions" in result.message


@pytest.mark.asyncio
async def test_chat_no_args(mock_app):
    """Test chat command without arguments"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/chat")
    
    mock_app.session_manager = MagicMock()
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "Usage:" in result.message


@pytest.mark.asyncio
async def test_chat_unknown_subcommand(mock_app):
    """Test chat command with unknown subcommand"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=["unknown"], raw_input="/chat unknown")
    
    mock_app.session_manager = MagicMock()
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "Unknown subcommand" in result.message


@pytest.mark.asyncio
async def test_chat_resume_command(mock_app):
    """Test chat resume subcommand"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=["resume", "session-1"], raw_input="/chat resume session-1")

    result = await cmd.execute(ctx)

    assert result.success is True
    mock_app.resume_session.assert_called_once_with("session-1")


@pytest.mark.asyncio
async def test_chat_delete_command(mock_app):
    """Test chat delete subcommand"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=["delete", "session-1"], raw_input="/chat delete session-1")

    mock_app.session_manager = MagicMock()
    mock_app.session_manager.delete_session = MagicMock(return_value=True)

    result = await cmd.execute(ctx)

    assert result.success is True
    mock_app.session_manager.delete_session.assert_called_once_with("session-1")
