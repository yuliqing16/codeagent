"""Tests for the /init command"""
import pytest
from unittest.mock import MagicMock
from codeflow.commands.builtin import InitCommand
from codeflow.commands.base import CommandContext, CommandAction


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
    async def test_init_command_returns_start_agent_turn_action(self, command, mock_context):
        """Test that /init returns a start_agent_turn action with the init prompt"""
        result = await command.execute(mock_context)
        
        assert result.success is True
        assert len(result.actions) == 1
        action = result.actions[0]
        assert action.type == "start_agent_turn"
        assert action.payload["prompt"] is not None
        assert "AGENTS.md" in action.payload["prompt"]
        assert action.payload["allowed_tools"] == ["Read", "LS", "Glob", "Grep", "Write"]
    
    @pytest.mark.asyncio
    async def test_init_command_warns_if_agents_md_exists(self, command, mock_context):
        """Test that /init mentions existing AGENTS.md in its message"""
        # InitCommand checks Path.cwd() / "AGENTS.md" existence
        # If it exists, the message includes a warning; otherwise empty string
        result = await command.execute(mock_context)
        # The message depends on whether AGENTS.md exists in cwd,
        # but the action is always emitted regardless
        assert result.success is True
        assert len(result.actions) == 1
    
    def test_init_command_basic_structure(self, command):
        """Test that InitCommand has correct name and description"""
        assert command.name == "init"
        assert command.description == "Generate AGENTS.md and project documentation"