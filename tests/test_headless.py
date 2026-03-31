from unittest.mock import MagicMock, patch

import pytest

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

        runner.agent.process = lambda _message: gen()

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

        runner.agent.process = lambda _message: gen()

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
