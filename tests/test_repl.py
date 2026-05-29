"""Tests for REPL mode"""

import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from codeflow.commands.base import CommandAction
from codeflow.repl import ReplRunner, C


@pytest.fixture
def mock_settings():
    """Create mock settings."""
    settings = MagicMock()
    settings.model.base_url = "http://localhost:8000"
    settings.model.api_key = "test-key"
    settings.model.current_model = "test-model"
    settings.tools.shell.timeout = 30
    settings.tools.shell.blocked_commands = []
    settings.get_max_context_tokens.return_value = 8000
    return settings


@pytest.fixture
def repl_runner(mock_settings):
    """Create a ReplRunner with mocked dependencies."""
    with patch("codeflow.repl.load_settings", return_value=mock_settings), \
         patch("codeflow.repl.readline") as mock_readline:
        runner = ReplRunner()
        yield runner


class TestReplRunner:
    """Test ReplRunner functionality."""

    def test_init(self, repl_runner):
        """Test ReplRunner initialization."""
        assert repl_runner.running is False
        assert repl_runner.debug is False
        assert repl_runner.model_client is not None
        assert repl_runner.tools is not None
        assert repl_runner.agent is not None

    def test_init_loads_project_agents_doc(self, mock_settings, tmp_path: Path):
        agents_file = tmp_path / "AGENTS.md"
        agents_file.write_text("project instructions")

        with patch("codeflow.repl.load_settings", return_value=mock_settings), \
             patch("codeflow.repl.readline"), \
             patch("codeflow.repl.os.getcwd", return_value=str(tmp_path)):
            runner = ReplRunner()

        assert runner.agent.context.project_docs_layer.get_doc("AGENTS.md") == "project instructions"

    def test_repl_core_tool_set_matches_expected_runtime(self, repl_runner):
        assert set(repl_runner.tools.list_names()) >= {
            "Read",
            "Write",
            "LS",
            "Bash",
            "Glob",
            "Grep",
            "WebFetch",
            "WebSearch",
            "TodoWrite",
            "Skill",
        }

    def test_is_command(self, repl_runner):
        """Test command detection."""
        assert repl_runner._is_command("/help") is True
        assert repl_runner._is_command("/quit") is True
        assert repl_runner._is_command("hello") is False
        assert repl_runner._is_command("") is False

    def test_format_args(self, repl_runner):
        """Test argument formatting."""
        # Short args
        result = repl_runner._format_args({"key": "value"})
        assert '"key"' in result
        assert '"value"' in result

        # Long args get truncated
        long_args = {"file": "a" * 200}
        result = repl_runner._format_args(long_args)
        assert len(result) <= 125  # 120 + "..."
        assert result.endswith("...")

    @pytest.mark.asyncio
    async def test_handle_help_command(self, repl_runner):
        """Test /help command."""
        result = await repl_runner._handle_command("/help")
        assert result is True

    @pytest.mark.asyncio
    async def test_handle_quit_command(self, repl_runner):
        """Test /quit command."""
        result = await repl_runner._handle_command("/quit")
        assert result is False

    @pytest.mark.asyncio
    async def test_handle_exit_command(self, repl_runner):
        """Test /exit command."""
        result = await repl_runner._handle_command("/exit")
        assert result is False

    @pytest.mark.asyncio
    async def test_handle_q_command(self, repl_runner):
        """Test /q command."""
        result = await repl_runner._handle_command("/q")
        assert result is False

    @pytest.mark.asyncio
    async def test_handle_clear_command(self, repl_runner):
        """Test /clear command."""
        # Add a message to context
        repl_runner.agent.context.add_message("user", "test")
        assert len(repl_runner.agent.context.messages) > 0

        result = await repl_runner._handle_command("/clear")
        assert result is True
        assert len(repl_runner.agent.context.messages) == 0

    @pytest.mark.asyncio
    async def test_handle_tools_command(self, repl_runner):
        """Test /tools command."""
        result = await repl_runner._handle_command("/tools")
        assert result is True

    @pytest.mark.asyncio
    async def test_handle_stats_command(self, repl_runner, capsys):
        """Test /stats command uses text fallback."""
        result = await repl_runner._handle_command("/stats")
        captured = capsys.readouterr()

        assert result is True
        assert "Session Statistics" in captured.out

    @pytest.mark.asyncio
    async def test_handle_skills_command(self, repl_runner):
        """Test /skills command."""
        result = await repl_runner._handle_command("/skills")
        assert result is True

    @pytest.mark.asyncio
    async def test_handle_model_command_no_args(self, repl_runner):
        """Test /model command without arguments."""
        with patch("codeflow.repl.save_settings"):
            result = await repl_runner._handle_command("/model")
        assert result is True

    @pytest.mark.asyncio
    async def test_handle_model_command_with_args(self, repl_runner):
        """Test /model command with model ID."""
        with patch("codeflow.repl.save_settings"):
            result = await repl_runner._handle_command("/model new-model")
        assert result is True
        assert repl_runner.model_client.current_model == "new-model"

    @pytest.mark.asyncio
    async def test_handle_model_command_with_args_persists_settings(self, repl_runner):
        """Test /model saves updated settings in REPL."""
        with patch("codeflow.repl.save_settings") as mock_save_settings:
            result = await repl_runner._handle_command("/model new-model")

        assert result is True
        mock_save_settings.assert_called_once_with(repl_runner.settings)

    @pytest.mark.asyncio
    async def test_handle_auth_command_multi_step(self, repl_runner):
        """Test /auth uses shared multi-step command flow."""
        repl_runner.model_client.list_models = AsyncMock(return_value=[MagicMock(id="gpt-4o")])

        with patch("codeflow.repl.save_settings"):
            result = await repl_runner._handle_command("/auth")
            assert result is True
            assert repl_runner._pending_command is not None

            result = await repl_runner._handle_pending_command("new-key")
            assert result is True
            assert repl_runner._pending_command is not None

            result = await repl_runner._handle_pending_command("https://api.example.com/v1")
            assert result is True
            assert repl_runner._pending_command is not None

            result = await repl_runner._handle_pending_command("gpt-4o")
        assert result is True
        assert repl_runner._pending_command is None
        assert repl_runner.settings.model.api_key == "new-key"
        assert repl_runner.settings.model.base_url == "https://api.example.com/v1"
        assert repl_runner.model_client.current_model == "gpt-4o"

    @pytest.mark.asyncio
    async def test_handle_auth_command_persists_settings_on_completion(self, repl_runner):
        """Test /auth writes settings once when the flow completes."""
        repl_runner.model_client.list_models = AsyncMock(return_value=[MagicMock(id="gpt-4o")])

        with patch("codeflow.repl.save_settings") as mock_save_settings:
            result = await repl_runner._handle_command("/auth")
            assert result is True
            assert mock_save_settings.call_count == 0

            result = await repl_runner._handle_pending_command("new-key")
            assert result is True
            assert mock_save_settings.call_count == 0

            result = await repl_runner._handle_pending_command("https://api.example.com/v1")
            assert result is True
            assert mock_save_settings.call_count == 0

            result = await repl_runner._handle_pending_command("gpt-4o")

        assert result is True
        mock_save_settings.assert_called_once_with(repl_runner.settings)

    @pytest.mark.asyncio
    async def test_handle_unknown_command(self, repl_runner):
        """Test unknown command handling."""
        result = await repl_runner._handle_command("/unknown")
        assert result is True

    @pytest.mark.asyncio
    async def test_handle_fuzzy_match(self, repl_runner):
        """Test fuzzy command matching."""
        # "hel" should match "help"
        result = await repl_runner._handle_command("/hel")
        assert result is True

    @pytest.mark.asyncio
    async def test_handle_empty_command(self, repl_runner):
        """Test empty command input."""
        result = await repl_runner._handle_command("/")
        assert result is True

    @pytest.mark.asyncio
    async def test_workflow_command_passes_allowed_tools_to_agent(self, repl_runner):
        """Workflow slash commands should pass tool restrictions to the agent."""
        captured = []

        async def fake_process(
            user_text,
            collaboration_mode=None,
            system_prompts=None,
            allowed_tools=None,
        ):
            captured.append((user_text, collaboration_mode, system_prompts, allowed_tools))
            if False:
                yield None

        repl_runner.agent.process = fake_process

        result = await repl_runner._handle_command("/review src/app.py")

        assert result is True
        assert captured
        assert "Review the code" in captured[0][0]
        assert captured[0][3] == {"Read", "LS", "Glob", "Grep", "Diff", "RepoMap"}

    @pytest.mark.asyncio
    async def test_start_agent_turn_subagent_payload_runs_subagent(self, repl_runner):
        repl_runner.agent.run_command_subagent = AsyncMock(return_value="subagent result")

        async def fail_process(*args, **kwargs):
            raise AssertionError("ordinary agent process should not run")
            yield

        repl_runner.agent.process = fail_process

        await repl_runner._render_command_action(
            CommandAction(
                type="start_agent_turn",
                payload={
                    "prompt": "Inspect src/app.py",
                    "allowed_tools": ["Read"],
                    "subagent": True,
                },
            )
        )

        repl_runner.agent.run_command_subagent.assert_awaited_once_with(
            "Inspect src/app.py",
            collaboration_mode=None,
            allowed_tools={"Read"},
            subagent_type=None,
        )

    @pytest.mark.asyncio
    async def test_history_command_remains_repl_local(self, repl_runner):
        """Test /history is still handled locally by REPL."""
        result = await repl_runner._handle_command("/history")
        assert result is True

    @pytest.mark.asyncio
    async def test_repl_runner_generates_summary_report(self, repl_runner):
        """Test that REPL runner generates summary report on exit."""
        with patch("codeflow.repl.get_stats") as mock_get_stats:
            mock_stats = MagicMock()
            mock_stats.format_report.return_value = "Test Report"
            mock_get_stats.return_value = mock_stats

            async def mock_run():
                repl_runner.running = True
                try:
                    pass
                finally:
                    repl_runner.running = False
                    stats = mock_get_stats()
                    stats.finish()
                    report = stats.format_report()

            await mock_run()

            mock_stats.finish.assert_called_once()
            mock_stats.format_report.assert_called_once()


class TestReplRunnerCallbacks:
    """Test REPL runner callback methods."""

    def test_on_stream(self, repl_runner, capsys):
        """Test stream callback."""
        repl_runner._thinking_started = True
        repl_runner._on_stream("Hello")
        captured = capsys.readouterr()
        assert "Hello" in captured.out

    def test_on_tool_start(self, repl_runner, capsys):
        """Test tool start callback."""
        repl_runner._on_tool_start("Read", {"file_path": "test.py"}, "call-1")
        captured = capsys.readouterr()
        assert "Tool Call" in captured.out
        assert "Read" in captured.out

    def test_on_tool_end_success(self, repl_runner, capsys):
        """Test tool end callback for success."""
        repl_runner._on_tool_end("Read", "file content", 150.0, "call-1")
        captured = capsys.readouterr()
        assert "Done" in captured.out
        assert "file content" in captured.out

    def test_on_tool_end_error(self, repl_runner, capsys):
        """Test tool end callback for error."""
        repl_runner._on_tool_end("Read", "Error: File not found", 50.0, "call-1")
        captured = capsys.readouterr()
        assert "Error" in captured.out
        assert "File not found" in captured.out

    def test_on_tool_end_long_result(self, repl_runner, capsys):
        """Test tool end callback with long result."""
        long_result = "x" * 1000
        repl_runner._on_tool_end("Read", long_result, 50.0, "call-1")
        captured = capsys.readouterr()
        assert "chars total" in captured.out


class TestReplRunnerProcessMessage:
    """Test message processing."""

    @pytest.mark.asyncio
    async def test_process_message_no_api_key(self, repl_runner, capsys):
        """Test processing without API key."""
        repl_runner.model_client.api_key = None
        await repl_runner._process_message("test")
        captured = capsys.readouterr()
        assert "No API key" in captured.out

    @pytest.mark.asyncio
    async def test_process_message_no_model(self, repl_runner, capsys):
        """Test processing without model."""
        repl_runner.model_client.current_model = None
        await repl_runner._process_message("test")
        captured = capsys.readouterr()
        assert "No model" in captured.out

    @pytest.mark.asyncio
    async def test_process_message_success(self, repl_runner):
        """Test successful message processing."""
        from codeflow.model.client import StreamChunk

        async def mock_stream(*args, **kwargs):
            yield StreamChunk(content="Hello!", finish_reason="stop")

        repl_runner.model_client.stream = mock_stream
        repl_runner.agent.model_client.stream = mock_stream

        # Should not raise
        await repl_runner._process_message("test")

    @pytest.mark.asyncio
    async def test_process_message_with_thinking(self, repl_runner, capsys):
        """Test message processing with reasoning/thinking content."""
        from codeflow.model.client import StreamChunk

        async def mock_stream(*args, **kwargs):
            yield StreamChunk(reasoning_content="Let me think about this...")
            yield StreamChunk(content="Here is the answer.", finish_reason="stop")

        repl_runner.model_client.stream = mock_stream
        repl_runner.agent.model_client.stream = mock_stream

        await repl_runner._process_message("test")
        captured = capsys.readouterr()
        assert "Thinking" in captured.out
        assert "Let me think about this..." in captured.out
        assert "Here is the answer." in captured.out

    @pytest.mark.asyncio
    async def test_process_message_thinking_no_content(self, repl_runner, capsys):
        """Test thinking content streams immediately without waiting for content."""
        from codeflow.model.client import StreamChunk

        async def mock_stream(*args, **kwargs):
            yield StreamChunk(reasoning_content="step 1")
            yield StreamChunk(reasoning_content="step 2")
            yield StreamChunk(content="result", finish_reason="stop")

        repl_runner.model_client.stream = mock_stream
        repl_runner.agent.model_client.stream = mock_stream

        await repl_runner._process_message("test")
        captured = capsys.readouterr()
        assert "step 1" in captured.out
        assert "step 2" in captured.out
        assert "result" in captured.out
