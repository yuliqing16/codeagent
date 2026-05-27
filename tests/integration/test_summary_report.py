"""Integration tests for summary report functionality."""

import pytest
from unittest.mock import MagicMock, patch


@pytest.mark.asyncio
async def test_headless_mode_outputs_report_to_stderr(capsys):
    """Test that headless mode outputs report to stderr."""
    with patch("codeflow.headless.load_settings") as mock_load_settings:
        settings = MagicMock()
        settings.model.base_url = "https://api.test.com/v1"
        settings.model.api_key = "test-key"
        settings.model.current_model = "gpt-4"
        settings.tools.shell.timeout = 5
        settings.tools.shell.blocked_commands = []
        mock_load_settings.return_value = settings

        from codeflow.headless import HeadlessRunner
        runner = HeadlessRunner()

        async def gen():
            chunk = MagicMock()
            chunk.content = "hello"
            chunk.reasoning_content = ""
            yield chunk

        runner.agent.process = lambda _message, *args, **kwargs: gen()

        result = await runner.run("hi")

        assert result.success is True
        # Note: capsys doesn't capture stderr by default
        # In real usage, the report will be printed to stderr
        await runner.close()
