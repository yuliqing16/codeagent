"""Tests for built-in commands"""

import json
import pytest
from unittest.mock import MagicMock, AsyncMock

from codeflow.commands.base import CommandContext, CommandResult
from codeflow.commands.builtin import (
    HelpCommand, ClearCommand, AboutCommand,
    ToolsCommand, SkillsCommand, QuitCommand,
    ModelCommand, AuthCommand, ChatCommand,
    VerifyCommand, DiffCommand, FormatCommand, RevertCommand, EvalCommand,
    MonitorCommand, ExportCommand, MentionCommand, EndpointsCommand,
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
    assert "[Help]" in result.message
    assert "(?)" in result.message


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


@pytest.mark.asyncio
async def test_model_command_tui_opens_picker(mock_app):
    cmd = ModelCommand()
    mock_app.command_ui = "tui"
    ctx = CommandContext(app=mock_app, args=[], raw_input="/models")

    result = await cmd.execute(ctx)

    assert result.success is True
    assert result.actions[0].type == "open_model_picker"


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
async def test_auth_command_tui_opens_endpoint_manager(mock_app):
    cmd = AuthCommand()
    mock_app.command_ui = "tui"
    ctx = CommandContext(app=mock_app, args=[], raw_input="/auth")

    result = await cmd.execute(ctx)

    assert result.success is True
    assert result.require_input is False
    assert result.actions[0].type == "open_endpoint_manager"


@pytest.mark.asyncio
async def test_endpoints_command_tui_opens_endpoint_manager(mock_app):
    cmd = EndpointsCommand()
    mock_app.command_ui = "tui"
    ctx = CommandContext(app=mock_app, args=[], raw_input="/endpoints")

    result = await cmd.execute(ctx)

    assert result.success is True
    assert result.actions[0].type == "open_endpoint_manager"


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


@pytest.mark.asyncio
async def test_verify_command_runs_verify_tool(mock_app):
    cmd = VerifyCommand()
    mock_tool = AsyncMock()
    mock_tool.execute.return_value = "Verification: passed"
    mock_app.tools.get.return_value = mock_tool

    result = await cmd.execute(CommandContext(
        app=mock_app,
        args=["python", "-m", "pytest", "tests/", "-q"],
        raw_input="/verify python -m pytest tests/ -q",
    ))

    assert result.success is True
    assert "Verification: passed" in result.message
    mock_tool.execute.assert_awaited_once_with(command="python -m pytest tests/ -q")


@pytest.mark.asyncio
async def test_diff_command_runs_diff_tool(mock_app):
    cmd = DiffCommand()
    mock_tool = AsyncMock()
    mock_tool.execute.return_value = "--- diff ---"
    mock_app.tools.get.return_value = mock_tool

    result = await cmd.execute(CommandContext(app=mock_app, args=["/tmp/a.py"], raw_input="/diff /tmp/a.py"))

    assert result.success is True
    assert "--- diff ---" in result.message
    mock_tool.execute.assert_awaited_once_with(file_path="/tmp/a.py")


@pytest.mark.asyncio
async def test_format_command_requires_path(mock_app):
    result = await FormatCommand().execute(CommandContext(app=mock_app, args=[], raw_input="/format"))

    assert result.success is True
    assert "Usage:" in result.message


@pytest.mark.asyncio
async def test_revert_command_runs_revert_tool(mock_app):
    cmd = RevertCommand()
    mock_tool = AsyncMock()
    mock_tool.execute.return_value = "Reverted /tmp/a.py"
    mock_app.tools.get.return_value = mock_tool

    result = await cmd.execute(CommandContext(app=mock_app, args=["/tmp/a.py"], raw_input="/revert /tmp/a.py"))

    assert result.success is True
    assert "Reverted" in result.message
    mock_tool.execute.assert_awaited_once_with(file_path="/tmp/a.py")


@pytest.mark.asyncio
async def test_eval_command_loads_tasks_and_reports(tmp_path, mock_app):
    tasks_file = tmp_path / "tasks.jsonl"
    tasks_file.write_text(json.dumps({
        "id": "t1",
        "prompt": "do it",
        "workdir": str(tmp_path),
        "verify_command": "python -c 'print(1)'",
    }) + "\n", encoding="utf-8")
    mock_agent = AsyncMock()
    mock_agent.run_task.return_value = "done"
    mock_app.agent = mock_agent

    result = await EvalCommand().execute(CommandContext(app=mock_app, args=[str(tasks_file)], raw_input=f"/eval {tasks_file}"))

    assert result.success is True
    assert "CodeFlow Eval Report" in result.message
    assert "Passed: 1" in result.message


@pytest.mark.asyncio
async def test_eval_command_writes_report_file(tmp_path, mock_app):
    tasks_file = tmp_path / "tasks.jsonl"
    report_file = tmp_path / "report.md"
    tasks_file.write_text(json.dumps({
        "id": "t1",
        "prompt": "do it",
        "workdir": str(tmp_path),
        "verify_command": "python -c 'print(1)'",
    }) + "\n", encoding="utf-8")
    mock_agent = AsyncMock()
    mock_agent.run_task.return_value = "done"
    mock_app.agent = mock_agent

    result = await EvalCommand().execute(CommandContext(
        app=mock_app,
        args=[str(tasks_file), "--report", str(report_file)],
        raw_input=f"/eval {tasks_file} --report {report_file}",
    ))

    assert result.success is True
    assert report_file.exists()
    assert "Report:" in result.message


@pytest.mark.asyncio
async def test_monitor_command_lists_background_tasks(mock_app):
    cmd = MonitorCommand()
    mock_tool = AsyncMock()
    mock_tool.execute.return_value = "bg:1 running pytest"
    mock_app.tools.get.return_value = mock_tool

    result = await cmd.execute(CommandContext(app=mock_app, args=["list"], raw_input="/monitor list"))

    assert result.success is True
    assert "bg:1" in result.message
    mock_tool.execute.assert_awaited_once_with(action="list")


@pytest.mark.asyncio
async def test_monitor_command_reads_background_task(mock_app):
    cmd = MonitorCommand()
    mock_tool = AsyncMock()
    mock_tool.execute.return_value = "[bg:1] running"
    mock_app.tools.get.return_value = mock_tool

    result = await cmd.execute(CommandContext(app=mock_app, args=["read", "bg:1", "20"], raw_input="/monitor read bg:1 20"))

    assert result.success is True
    mock_tool.execute.assert_awaited_once_with(action="read", task_id="bg:1", lines=20)


@pytest.mark.asyncio
async def test_export_command_writes_markdown_session(tmp_path, mock_app):
    export_file = tmp_path / "session.md"
    session = MagicMock()
    session.id = "session-1"
    session.title = "Example"
    session.model = "gpt-4"
    session.messages = [
        MagicMock(role="user", content="hello"),
        MagicMock(role="assistant", content="hi"),
    ]
    mock_app.session_manager = MagicMock()
    mock_app.session_manager.get_current_session.return_value = session

    result = await ExportCommand().execute(CommandContext(
        app=mock_app,
        args=[str(export_file)],
        raw_input=f"/export {export_file}",
    ))

    assert result.success is True
    assert export_file.exists()
    content = export_file.read_text(encoding="utf-8")
    assert "# CodeFlow Session Export" in content
    assert "hello" in content
    assert "hi" in content


@pytest.mark.asyncio
async def test_mention_command_loads_file_into_context(tmp_path, mock_app):
    file_path = tmp_path / "app.py"
    file_path.write_text("print('hello')\n", encoding="utf-8")
    mock_app.agent.context = MagicMock()
    mock_app.session_manager = MagicMock()

    result = await MentionCommand().execute(CommandContext(
        app=mock_app,
        args=[str(file_path)],
        raw_input=f"/mention {file_path}",
    ))

    assert result.success is True
    assert "Mentioned 1 file" in result.message
    mock_app.agent.context.add_file.assert_called_once()
    mock_app.session_manager.add_file.assert_called_once()
