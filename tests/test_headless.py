from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from codeflow.commands.base import CommandAction
from codeflow.headless import HeadlessResult, HeadlessRunner


@pytest.mark.asyncio
async def test_headless_runner_returns_success_result_for_content():
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        runner = HeadlessRunner()

        async def gen():
            chunk = MagicMock()
            chunk.content = "hello"
            chunk.reasoning_content = ""
            yield chunk

        runner.agent.process = lambda _message, *args, **kwargs: gen()

        result = await runner.run("hi")

        assert result == HeadlessResult(success=True, content="hello", error="", exit_code=0)
        await runner.close()


@pytest.mark.asyncio
async def test_headless_runner_distinguishes_empty_success_from_error():
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        runner = HeadlessRunner()

        async def gen():
            if False:
                yield None

        runner.agent.process = lambda _message, *args, **kwargs: gen()

        result = await runner.run("hi")

        assert result.success is True
        assert result.content == ""
        assert result.exit_code == 0
        await runner.close()


@pytest.mark.asyncio
async def test_headless_runner_returns_error_result_when_configuration_missing():
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = ""
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        runner = HeadlessRunner()
        result = await runner.run("hi")

        assert result.success is False
        assert result.exit_code == 1
        assert "API key" in result.error
        await runner.close()


@pytest.mark.asyncio
async def test_headless_runner_handles_local_slash_command_without_api_key():
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = ""
        settings.model.current_model = ""
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        runner = HeadlessRunner()
        result = await runner.run("/help")

        assert result.success is True
        assert "Available commands" in result.content
        await runner.close()


@pytest.mark.asyncio
async def test_headless_runner_slash_model_saves_settings():
    with patch("codeflow.headless.load_settings") as mock_load_settings, \
         patch("codeflow.headless.save_settings") as mock_save_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        runner = HeadlessRunner()
        result = await runner.run("/model gpt-4o")

        assert result.success is True
        assert "Model set to: gpt-4o" in result.content
        assert runner.model_client.current_model == "gpt-4o"
        mock_save_settings.assert_called_once_with(runner.settings)
        await runner.close()


@pytest.mark.asyncio
async def test_headless_workflow_slash_command_passes_allowed_tools_to_agent():
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        runner = HeadlessRunner()
        captured = []

        async def fake_process(
            user_text,
            collaboration_mode=None,
            system_prompts=None,
            allowed_tools=None,
        ):
            captured.append((user_text, collaboration_mode, system_prompts, allowed_tools))
            chunk = MagicMock()
            chunk.content = "reviewed"
            chunk.reasoning_content = ""
            yield chunk

        runner.agent.process = fake_process

        result = await runner.run("/review src/app.py")

        assert result.success is True
        assert result.content == "reviewed"
        assert captured
        assert "Review the code" in captured[0][0]
        assert captured[0][3] == {"Read", "LS", "Glob", "Grep", "Diff", "RepoMap"}
        await runner.close()


@pytest.mark.asyncio
async def test_headless_runner_generates_summary_report():
    """Test that headless runner generates summary report on exit."""
    with patch("codeflow.headless.load_settings") as mock_load_settings, \
         patch("codeflow.headless.get_stats") as mock_get_stats:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        mock_stats = MagicMock()
        mock_stats.format_report.return_value = "Test Report"
        mock_get_stats.return_value = mock_stats

        runner = HeadlessRunner()

        async def gen():
            chunk = MagicMock()
            chunk.content = "hello"
            chunk.reasoning_content = ""
            yield chunk

        runner.agent.process = lambda _message, *args, **kwargs: gen()

        result = await runner.run("hi")

        assert result.success is True
        mock_stats.finish.assert_called_once()
        mock_stats.format_report.assert_called_once()
        await runner.close()


@pytest.mark.asyncio
async def test_headless_start_agent_turn_subagent_payload_runs_subagent():
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        runner = HeadlessRunner()
        runner.agent.run_command_subagent = AsyncMock(return_value="subagent result")

        async def fail_process(*args, **kwargs):
            raise AssertionError("ordinary agent process should not run")
            yield

        runner.agent.process = fail_process

        output = await runner._render_command_action(
            CommandAction(
                type="start_agent_turn",
                payload={
                    "prompt": "Inspect src/app.py",
                    "allowed_tools": ["Read"],
                    "subagent": True,
                },
            )
        )

        assert output == "subagent result"
        runner.agent.run_command_subagent.assert_awaited_once_with(
            "Inspect src/app.py",
            collaboration_mode=None,
            allowed_tools={"Read"},
            subagent_type=None,
        )
        await runner.close()
