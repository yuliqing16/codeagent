"""Tests for StatsCommand"""

import pytest
from unittest.mock import Mock, AsyncMock, MagicMock
from codeflow.commands.builtin import StatsCommand
from codeflow.commands.base import CommandContext, CommandResult
from codeflow.stats_context import collect_stats_data


@pytest.fixture
def mock_app():
    """Create mock app with agent context"""
    app = Mock()

    # Mock agent and context
    app.agent = Mock()
    app.agent.model_client = Mock()
    app.agent.model_client.current_model = "gpt-4o"

    # Mock context with layers
    context = Mock()
    context.count_rendered_tokens = Mock(return_value=50000)
    context.max_tokens = 128000
    context.should_compress = Mock(return_value=False)
    context.should_warn_compression = Mock(return_value=False)

    # Mock layers
    context.system_layer = Mock()
    context.system_layer.count_tokens = Mock(return_value=5000)
    context.system_layer.prompt = "System prompt..."
    context.system_layer._encoder = Mock()
    context.system_layer._encoder.encode = Mock(return_value=[1, 2, 3])
    context.system_layer.encode = Mock(return_value=[1, 2, 3])

    context.project_docs_layer = Mock()
    context.project_docs_layer.count_tokens = Mock(return_value=3000)
    context.project_docs_layer.docs = {"AGENTS.md": "Content..."}

    context.project_layer = Mock()
    context.project_layer.count_tokens = Mock(return_value=10000)

    file1 = Mock()
    file1.path = "src/main.py"
    file1.content = "code..."
    file1.to_context_string = Mock(return_value="--- src/main.py ---\ncode...\n--- end ---")

    file2 = Mock()
    file2.path = "src/utils.py"
    file2.content = "code..."
    file2.to_context_string = Mock(return_value="--- src/utils.py ---\ncode...\n--- end ---")

    context.project_layer.files = {
        "src/main.py": file1,
        "src/utils.py": file2,
    }

    context.conversation_layer = Mock()
    context.conversation_layer.count_tokens = Mock(return_value=32000)
    context.conversation_layer.messages = [
        Mock(role="user"),
        Mock(role="assistant"),
        Mock(role="tool"),
    ]
    context.conversation_layer.summary = None

    app.agent.context = context

    # Mock settings
    app.settings = Mock()
    app.settings.get_max_context_tokens = Mock(return_value=128000)

    # Mock push_screen
    app.push_screen = Mock()

    return app


@pytest.mark.asyncio
async def test_stats_command_collects_data(mock_app):
    """Test that StatsCommand collects all required data"""
    cmd = StatsCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/stats")

    result = await cmd.execute(ctx)

    assert result.success
    assert mock_app.push_screen.called


@pytest.mark.asyncio
async def test_stats_command_basic_stats(mock_app):
    """Test basic stats collection"""
    cmd = StatsCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/stats")

    await cmd.execute(ctx)

    # Verify push_screen was called with StatsScreen
    assert mock_app.push_screen.called
    call_args = mock_app.push_screen.call_args
    screen = call_args[0][0]

    # Check stats data
    stats_data = screen.stats_data
    assert stats_data["basic"]["total_tokens"] == 50000
    assert stats_data["basic"]["max_tokens"] == 128000
    assert stats_data["basic"]["model"] == "gpt-4o"


def test_collect_stats_data_can_be_used_independently(mock_app):
    stats_data = collect_stats_data(mock_app)

    assert stats_data["basic"]["total_tokens"] == 50000
    assert stats_data["layers"]["project"]["items"] == 2
    assert stats_data["messages"]["total"] == 3
