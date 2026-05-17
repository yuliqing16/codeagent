"""Integration tests for /stats command"""

import pytest
from unittest.mock import Mock, patch
from codeflow.commands.builtin import StatsCommand
from codeflow.commands.base import CommandContext
from codeflow.tui.screens.stats import StatsScreen


@pytest.mark.asyncio
async def test_stats_command_full_flow():
    """Test complete flow from command to screen"""
    # Create mock app with realistic context
    app = Mock()
    app.agent = Mock()
    app.agent.model_client = Mock()
    app.agent.model_client.current_model = "gpt-4o"

    # Create real-like context mock
    context = Mock()
    context.count_rendered_tokens = Mock(return_value=75000)
    context.max_tokens = 128000
    context.should_compress = Mock(return_value=False)
    context.should_warn_compression = Mock(return_value=True)

    # Layers
    context.system_layer = Mock()
    context.system_layer.count_tokens = Mock(return_value=5000)
    context.system_layer._encoder = Mock()
    context.system_layer._encoder.encode = Mock(return_value=[1, 2, 3])
    context.system_layer.encode = Mock(return_value=[1, 2, 3])

    context.project_docs_layer = Mock()
    context.project_docs_layer.count_tokens = Mock(return_value=2000)
    context.project_docs_layer.docs = {"AGENTS.md": "# Agents\n"}

    context.project_layer = Mock()
    context.project_layer.count_tokens = Mock(return_value=15000)
    file_ctx = Mock()
    file_ctx.to_context_string = Mock(return_value="--- file.py ---\n# code\n--- end ---")
    context.project_layer.files = {"src/file.py": file_ctx}

    context.conversation_layer = Mock()
    context.conversation_layer.count_tokens = Mock(return_value=53000)
    context.conversation_layer.messages = [
        Mock(role="user"),
        Mock(role="assistant"),
        Mock(role="tool"),
        Mock(role="user"),
    ]
    context.conversation_layer.summary = None

    app.agent.context = context

    # Settings
    app.settings = Mock()
    app.settings.get_max_context_tokens = Mock(return_value=128000)

    # Track push_screen calls
    pushed_screens = []
    app.push_screen = Mock(side_effect=lambda s: pushed_screens.append(s))

    # Execute command
    cmd = StatsCommand()
    ctx = CommandContext(app=app, args=[], raw_input="/stats")
    result = await cmd.execute(ctx)

    # Verify result
    assert result.success
    assert "Opening stats" in result.message

    # Verify screen was pushed
    assert len(pushed_screens) == 1
    screen = pushed_screens[0]
    assert isinstance(screen, StatsScreen)

    # Verify stats data
    stats = screen.stats_data
    assert stats["basic"]["total_tokens"] == 75000
    assert stats["basic"]["needs_warn"] is True
    assert stats["layers"]["system"]["tokens"] == 5000
    assert stats["messages"]["total"] == 4
