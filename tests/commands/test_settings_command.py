"""Tests for SettingsCommand and SettingScreen helpers."""

import pytest
from unittest.mock import Mock, AsyncMock, MagicMock, PropertyMock

from codeflow.commands.base import CommandContext, CommandResult
from codeflow.commands.builtin import SettingsCommand
from codeflow.config.settings import (
    AgentSettings,
    RetrySettings,
    save_settings,
    Settings,
    ShellToolSettings,
    SubAgentSettings,
    ToolSettings,
    UISettings,
)
from codeflow.tui.screens.settings import (
    SettingField,
    _collect_fields,
    _get_nested,
    _set_nested,
    _get_default,
    _section_title,
    SECTION_LABELS,
)


# ── Unit tests for SettingScreen helpers ───────────────────────────────


def test_collect_fields_skips_model_section():
    """model section should be excluded since it's handled separately."""
    fields = _collect_fields(Settings())
    section_names = {f.section_name for f in fields}
    assert "model" not in section_names
    assert "agent" in section_names
    assert "tools" in section_names
    assert "ui" in section_names
    assert "subagent" in section_names
    assert "retry" in section_names


def test_collect_fields_includes_nested_shell_settings():
    fields = _collect_fields(Settings())
    shell_fields = [f for f in fields if f.path[:2] == ("tools", "shell")]
    assert len(shell_fields) > 0
    paths = {f.path for f in shell_fields}
    assert ("tools", "shell", "timeout") in paths
    assert ("tools", "shell", "blocked_commands") in paths


def test_collect_fields_agent_section():
    fields = _collect_fields(Settings())
    agent_fields = [f for f in fields if f.section_name == "agent"]
    assert len(agent_fields) >= 3
    field_map = {f.key: f for f in agent_fields}
    assert "max_context_tokens" in field_map
    assert "auto_compress" in field_map
    assert bool(field_map["auto_compress"].widget_id)


def test_setting_field_widget_id():
    field = SettingField("Label", "foo", str, ("agent", "foo"))
    assert field.widget_id == "sf-agent-foo"

    field2 = SettingField("Label", "bar", int, ("tools", "shell", "bar"))
    assert field2.widget_id == "sf-tools-shell-bar"


def test_get_set_nested():
    settings = Settings()
    assert _get_nested(settings, ("agent", "max_context_tokens")) == 100000
    _set_nested(settings, ("agent", "max_context_tokens"), 50000)
    assert _get_nested(settings, ("agent", "max_context_tokens")) == 50000

    # Nested shell settings
    assert _get_nested(settings, ("tools", "shell", "timeout")) == 30
    _set_nested(settings, ("tools", "shell", "timeout"), 60)
    assert _get_nested(settings, ("tools", "shell", "timeout")) == 60


def test_get_default():
    from codeflow.config.settings import AgentSettings

    default = _get_default(AgentSettings, "max_context_tokens")
    assert default == 100000

    default_bool = _get_default(AgentSettings, "auto_compress")
    assert default_bool is True

    default_list = _get_default(ShellToolSettings, "blocked_commands")
    assert isinstance(default_list, list)
    assert "rm -rf /" in default_list


def test_section_title():
    assert _section_title("agent") == "Agent"
    assert _section_title("tools") == "Tools"
    assert _section_title("shell") == "Shell Tool"
    assert _section_title("retry") == "Retry"


# ── SettingsCommand tests ──────────────────────────────────────────────


@pytest.fixture
def mock_app():
    app = MagicMock()
    app.command_ui = ""
    app.push_screen = MagicMock()

    # Real settings object with defaults
    app.settings = Settings()

    # Mock methods that SettingScreen might call
    app.sync_settings = MagicMock()
    app.agent = MagicMock()
    app.agent.context = MagicMock()
    app.agent.context.max_tokens = 100000

    return app


@pytest.mark.asyncio
async def test_settings_command_metadata():
    cmd = SettingsCommand()
    assert cmd.name == "settings"
    assert "setting" in cmd.aliases
    assert "config" in cmd.aliases
    assert "prefs" in cmd.aliases
    assert cmd.category == "Settings"


@pytest.mark.asyncio
async def test_settings_command_tui_opens_screen(mock_app):
    """In TUI mode, /settings should open the SettingScreen."""
    cmd = SettingsCommand()
    mock_app.command_ui = "tui"
    ctx = CommandContext(app=mock_app, args=[], raw_input="/settings")

    result = await cmd.execute(ctx)

    assert result.success is True
    assert len(result.actions) == 1
    assert result.actions[0].type == "open_settings_screen"


@pytest.mark.asyncio
async def test_settings_command_non_tui_shows_summary(mock_app):
    """In non-TUI mode, /settings should show current settings."""
    cmd = SettingsCommand()
    mock_app.command_ui = ""
    ctx = CommandContext(app=mock_app, args=[], raw_input="/settings")

    result = await cmd.execute(ctx)

    assert result.success is True
    assert "Current Settings" in result.message
    assert "Agent" in result.message
    assert "Tools" in result.message
    assert "Retry" in result.message
    assert "agent.max_context_tokens" in result.message
    assert "tools.shell.timeout" in result.message


@pytest.mark.asyncio
async def test_settings_command_apply_single_key_value(mock_app):
    """/settings agent.max_context_tokens=32000 should apply and save."""
    cmd = SettingsCommand()
    ctx = CommandContext(
        app=mock_app,
        args=["agent.max_context_tokens=32000"],
        raw_input="/settings agent.max_context_tokens=32000",
    )

    result = await cmd.execute(ctx)

    assert result.success is True
    assert mock_app.settings.agent.max_context_tokens == 32000


@pytest.mark.asyncio
async def test_settings_command_apply_bool_value(mock_app):
    """/settings agent.auto_compress=false should work."""
    cmd = SettingsCommand()
    assert mock_app.settings.agent.auto_compress is True

    ctx = CommandContext(
        app=mock_app,
        args=["agent.auto_compress=false"],
        raw_input="/settings agent.auto_compress=false",
    )

    result = await cmd.execute(ctx)

    assert result.success is True
    assert mock_app.settings.agent.auto_compress is False


@pytest.mark.asyncio
async def test_settings_command_apply_float_value(mock_app):
    """/settings agent.compress_threshold=0.85 should work."""
    cmd = SettingsCommand()
    ctx = CommandContext(
        app=mock_app,
        args=["agent.compress_threshold=0.85"],
        raw_input="/settings agent.compress_threshold=0.85",
    )

    result = await cmd.execute(ctx)

    assert result.success is True
    assert mock_app.settings.agent.compress_threshold == 0.85


@pytest.mark.asyncio
async def test_settings_command_apply_nested_shell_timeout(mock_app):
    """/settings tools.shell.timeout=120 should update nested shell settings."""
    cmd = SettingsCommand()
    assert mock_app.settings.tools.shell.timeout == 30

    ctx = CommandContext(
        app=mock_app,
        args=["tools.shell.timeout=120"],
        raw_input="/settings tools.shell.timeout=120",
    )

    result = await cmd.execute(ctx)

    assert result.success is True
    assert mock_app.settings.tools.shell.timeout == 120


@pytest.mark.asyncio
async def test_settings_command_apply_unknown_key_errors(mock_app):
    """/settings nonexistent.key=1 should return an error."""
    cmd = SettingsCommand()
    ctx = CommandContext(
        app=mock_app,
        args=["nonexistent.key=1"],
        raw_input="/settings nonexistent.key=1",
    )

    result = await cmd.execute(ctx)

    assert result.success is False
    assert "Unknown setting" in result.message


@pytest.mark.asyncio
async def test_settings_command_apply_invalid_format(mock_app):
    """/settings badformat should error."""
    cmd = SettingsCommand()
    ctx = CommandContext(
        app=mock_app,
        args=["badformat"],
        raw_input="/settings badformat",
    )

    result = await cmd.execute(ctx)

    assert result.success is False
    assert "Invalid format" in result.message


@pytest.mark.asyncio
async def test_settings_command_apply_multiple_keys(mock_app):
    """/settings with multiple key=value pairs."""
    cmd = SettingsCommand()
    ctx = CommandContext(
        app=mock_app,
        args=[
            "agent.max_context_tokens=64000",
            "agent.auto_compress=false",
            "tools.default_timeout_ms=600000",
        ],
        raw_input="/settings agent.max_context_tokens=64000 agent.auto_compress=false tools.default_timeout_ms=600000",
    )

    result = await cmd.execute(ctx)

    assert result.success is True
    assert mock_app.settings.agent.max_context_tokens == 64000
    assert mock_app.settings.agent.auto_compress is False
    assert mock_app.settings.tools.default_timeout_ms == 600000


# ── Test the setup registration ────────────────────────────────────────


def test_settings_command_registered_in_registry(tmp_path):
    from codeflow.commands.setup import build_builtin_command_registry

    registry = build_builtin_command_registry(cwd=tmp_path)

    cmd = registry.get("settings")
    assert cmd is not None
    assert cmd.name == "settings"

    # Aliases
    assert registry.get("setting") is cmd
    assert registry.get("config") is cmd
    assert registry.get("prefs") is cmd


def test_setting_screen_imports():
    """Verify SettingScreen can be imported and used."""
    from codeflow.tui.screens.settings import SettingScreen
    from codeflow.tui.screens import SettingScreen as SS

    assert SettingScreen is SS