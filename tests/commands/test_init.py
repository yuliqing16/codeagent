"""Tests for the /init command"""
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from codeflow.commands.builtin import InitCommand
from codeflow.commands.base import CommandContext


class TestInitCommand:
    """Test suite for InitCommand"""
    
    @pytest.fixture
    def command(self):
        return InitCommand()
    
    @pytest.fixture
    def mock_context(self):
        ctx = MagicMock(spec=CommandContext)
        ctx.app = MagicMock()
        ctx.app.agent = MagicMock()
        ctx.args = []
        ctx.raw_input = ""
        return ctx
    
    @pytest.mark.asyncio
    async def test_init_command_triggers_skill(self, command, mock_context):
        """Test that /init activates project-initialization skill"""
        # Create mock tool instance
        mock_tool_instance = MagicMock()
        mock_tool_instance.execute = AsyncMock(return_value="Documentation generated successfully")
        
        # Create mock class that returns our instance
        mock_tool_class = MagicMock(return_value=mock_tool_instance)
        
        # Mock chat widget and status bar
        mock_chat = MagicMock()
        mock_status_bar = MagicMock()
        mock_input_container = MagicMock()
        mock_input_container.get_status_bar.return_value = mock_status_bar
        
        def mock_query_one(selector, widget_type=None):
            if "chat-panel" in selector:
                return mock_chat
            elif "input-container" in selector:
                return mock_input_container
            return MagicMock()
        
        mock_context.app.query_one.side_effect = mock_query_one
        
        # Patch the imported class at the module level
        with patch('codeflow.commands.builtin.ActivateSkillTool', mock_tool_class):
            result = await command.execute(mock_context)
            
            assert result.success is True
            # "initialization started" message is now added via chat.add_message()
            mock_chat.add_message.assert_any_call("system", "🚀 Project initialization started...")
            # Status bar should be updated
            mock_status_bar.update_status.assert_any_call("thinking")
            mock_status_bar.stop.assert_called_once()
            mock_tool_class.assert_called_once_with(mock_context.app.agent)
            # Verify execute was called without on_stream callback (using app's callbacks)
            mock_tool_instance.execute.assert_called_once()
            call_args = mock_tool_instance.execute.call_args
            assert call_args[0][0] == "project-initialization"
            assert "Initialize project documentation" in call_args[0][1]
    
    @pytest.mark.asyncio
    async def test_init_command_handles_error(self, command, mock_context):
        """Test error handling when skill activation fails"""
        # Create mock class that raises exception
        mock_tool_class = MagicMock(side_effect=Exception("Skill not found"))
        
        # Mock chat widget and status bar for the initial message
        mock_chat = MagicMock()
        mock_status_bar = MagicMock()
        mock_input_container = MagicMock()
        mock_input_container.get_status_bar.return_value = mock_status_bar
        
        def mock_query_one(selector, widget_type=None):
            if "chat-panel" in selector:
                return mock_chat
            elif "input-container" in selector:
                return mock_input_container
            return MagicMock()
        
        mock_context.app.query_one.side_effect = mock_query_one
        
        # Patch the imported class at the module level
        with patch('codeflow.commands.builtin.ActivateSkillTool', mock_tool_class):
            result = await command.execute(mock_context)
            
            assert result.success is False
            assert "Failed to initialize" in result.message
    
    def test_init_command_basic_structure(self, command):
        """Test that InitCommand has correct name and description"""
        assert command.name == "init"
        assert command.description == "Generate AGENTS.md and project documentation"