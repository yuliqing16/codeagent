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
        
        # Patch the imported class at the module level
        with patch('codeflow.commands.builtin.ActivateSkillTool', mock_tool_class):
            result = await command.execute(mock_context)
            
            assert result.success is True
            assert "initialization started" in result.message
            mock_tool_class.assert_called_once_with(mock_context.app.agent)
            mock_tool_instance.execute.assert_called_once_with(
                "project-initialization",
                "Initialize project documentation for: ."
            )
    
    @pytest.mark.asyncio
    async def test_init_command_handles_error(self, command, mock_context):
        """Test error handling when skill activation fails"""
        # Create mock class that raises exception
        mock_tool_class = MagicMock(side_effect=Exception("Skill not found"))
        
        # Patch the imported class at the module level
        with patch('codeflow.commands.builtin.ActivateSkillTool', mock_tool_class):
            result = await command.execute(mock_context)
            
            assert result.success is False
            assert "Failed to initialize" in result.message
    
    def test_init_command_basic_structure(self, command):
        """Test that InitCommand has correct name and description"""
        assert command.name == "init"
        assert command.description == "Generate AGENTS.md and project documentation"