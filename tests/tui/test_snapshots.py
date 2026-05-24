"""Snapshot tests for CodeFlow TUI visual regression testing.

These tests use pytest-textual-snapshot to capture SVG screenshots
of the UI and detect visual changes.

To run snapshot tests:
  pytest tests/tui/test_snapshots.py

To update snapshots (after visual changes):
  pytest tests/tui/test_snapshots.py --snapshot-update
"""

import pytest
from unittest.mock import patch

from codeflow.config.settings import (
    Settings, ModelSettings, AgentSettings,
    ToolSettings, ShellToolSettings, RetrySettings
)


async def _wait_until(pilot, predicate, *, attempts: int = 50):
    for _ in range(attempts):
        if predicate():
            return
        await pilot.pause()
    assert predicate()


@pytest.fixture
def mock_settings():
    """Create mock settings for testing"""
    return Settings(
        model=ModelSettings(
            base_url="https://api.test.com/v1",
            api_key="test-key",
            current_model="gpt-4"
        ),
        agent=AgentSettings(),
        tools=ToolSettings(shell=ShellToolSettings(timeout=5)),
        retry=RetrySettings(max_attempts=1)
    )


@pytest.fixture(autouse=True)
def stable_project_docs():
    """Keep visual snapshots independent of the repository AGENTS.md length."""
    def load_stable_project_docs(context_manager, cwd=None):
        content = "project instructions\n" + ("stable snapshot context " * 340)
        context_manager.add_project_doc("AGENTS.md", content)

    with patch(
        "codeflow.bootstrap.load_project_docs_into_context",
        side_effect=load_stable_project_docs,
    ):
        yield


@pytest.mark.snapshot
def test_initial_startup(snap_compare, mock_settings):
    """Snapshot test: App initial startup state"""
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 24)
        )
@pytest.mark.snapshot

def test_wide_screen_layout(snap_compare, mock_settings):
    """Snapshot test: Wide screen layout (100 columns)"""
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(100, 30)
        )
@pytest.mark.snapshot

def test_narrow_screen_layout(snap_compare, mock_settings):
    """Snapshot test: Narrow screen layout (60 columns)"""
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(60, 30)
        )
@pytest.mark.snapshot

def test_with_messages(snap_compare, mock_settings):
    """Snapshot test: Chat with some messages"""
    from codeflow.tui.app import CodeFlowApp
    
    async def setup_messages(pilot):
        """Add messages before taking snapshot"""
        chat = pilot.app.query_one("#chat-panel")
        chat.add_message("user", "Hello, can you help me with Python?")
        chat.add_message("assistant", "Of course! I'd be happy to help with Python.")
        chat.add_message("user", "How do I read a file?")
        await pilot.pause()
    
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 24),
            run_before=setup_messages
        )
@pytest.mark.snapshot

def test_command_completer_visible(snap_compare, mock_settings):
    """Snapshot test: Command completer dropdown visible"""
    from codeflow.tui.app import CodeFlowApp
    from codeflow.tui.widgets.input import CommandCompleter, UserInput
    
    async def show_completer(pilot):
        """Show command completer before taking snapshot"""
        input_widget = pilot.app.query_one(UserInput)
        input_widget.post_message(
            input_widget.CompletionRequested("he", 2)
        )
        completer = pilot.app.query_one("#command-completer", CommandCompleter)
        await _wait_until(pilot, completer.is_visible)
    
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 24),
            run_before=show_completer
        )
@pytest.mark.snapshot

def test_status_bar_with_context(snap_compare, mock_settings):
    """Snapshot test: Status bar showing context usage"""
    from codeflow.tui.app import CodeFlowApp
    from codeflow.tui.widgets.input import InputContainer
    from codeflow.tui.widgets.status_bar import StatusBarWidget
    
    async def set_context(pilot):
        """Set context usage before taking snapshot"""
        input_container = pilot.app.query_one("#input-container", InputContainer)
        status_bar = input_container.query_one("#status-bar", StatusBarWidget)
        status_bar.update_context(50000, 128000)  # 50k / 128k
        status_bar.start("thinking", "思考中...")
        await pilot.pause()
        status_bar.stop()  # 停止动画以避免时间显示导致 snapshot 不稳定
    
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 24),
            run_before=set_context
        )
@pytest.mark.snapshot
def test_preview_sidebar_with_file(snap_compare, mock_settings):
    """Snapshot test: Preview sidebar showing an opened file"""
    from codeflow.tui.app import CodeFlowApp
    from codeflow.tui.widgets.sidebar import AgentSidebarWidget

    async def show_preview(pilot):
        """Populate preview sidebar before taking snapshot"""
        sidebar = pilot.app.query_one("#preview-panel", AgentSidebarWidget)
        sidebar.show_file("codeflow/tui/app.py", "def main():\n    return 'ok'\n")
        await pilot.pause()

    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(100, 30),
            run_before=show_preview
        )
@pytest.mark.snapshot

def test_input_modes(snap_compare, mock_settings):
    """Snapshot test: Different input modes (prompt, command, shell)"""
    from codeflow.tui.app import CodeFlowApp
    from codeflow.tui.widgets.input import UserInput, InputMode
    
    async def set_shell_mode(pilot):
        """Set input to shell mode"""
        input_widget = pilot.app.query_one(UserInput)
        input_widget.current_mode = InputMode.SHELL
        input_widget.value = "echo hello"
        await pilot.pause()
    
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 24),
            run_before=set_shell_mode
        )
@pytest.mark.snapshot

def test_tall_terminal(snap_compare, mock_settings):
    """Snapshot test: Tall terminal (50 lines)"""
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 50)
        )
@pytest.mark.snapshot

def test_short_terminal(snap_compare, mock_settings):
    """Snapshot test: Short terminal (15 lines)"""
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 15)
        )
@pytest.mark.snapshot

def test_with_long_messages(snap_compare, mock_settings):
    """Snapshot test: Chat with long/wrapped messages"""
    from codeflow.tui.app import CodeFlowApp
    
    async def add_long_message(pilot):
        """Add a long message that wraps"""
        chat = pilot.app.query_one("#chat-panel")
        long_text = ("This is a very long message that should wrap to multiple lines "
                    "when displayed in the chat panel. It tests how the UI handles "
                    "text wrapping and message layout in the conversation view.")
        chat.add_message("user", long_text)
        await pilot.pause()
    
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 24),
            run_before=add_long_message
        )
@pytest.mark.snapshot

def test_empty_chat(snap_compare, mock_settings):
    """Snapshot test: Empty chat state"""
    from codeflow.tui.app import CodeFlowApp
    
    async def clear_chat(pilot):
        """Ensure chat is empty"""
        chat = pilot.app.query_one("#chat-panel")
        chat.clear()
        await pilot.pause()
    
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(80, 24),
            run_before=clear_chat
        )
@pytest.mark.snapshot

def test_mobile_layout(snap_compare, mock_settings):
    """Snapshot test: Mobile/narrow layout (40 columns)"""
    with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
        assert snap_compare(
            "../../codeflow/__main__.py",
            terminal_size=(40, 30)
        )
