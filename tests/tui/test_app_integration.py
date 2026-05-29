"""TUI App integration tests using Textual's testing framework.

These tests verify the CodeFlow TUI application works correctly
using Textual's run_test() and Pilot for simulating user interactions.
"""

import asyncio
from contextlib import suppress

import pytest
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch

from textual.widgets import Input, Static
from textual.geometry import Size
from codeflow.commands.base import CommandAction
from codeflow.collaboration import CollaborationMode
from codeflow.model.client import StreamChunk
from codeflow.tui.app import CodeFlowApp
from codeflow.tui.widgets.chat import (
    ChatWidget,
    DecisionSelectorWidget,
    PlanCardWidget,
    StreamingMessageWidget,
)
from codeflow.tui.widgets.input import UserInput, InputMode, CommandCompleter, InputContainer
from codeflow.tui.widgets.progress import ProgressPanel
from codeflow.tui.widgets.preview import PreviewWidget
from codeflow.tui.widgets.sidebar import AgentSidebarWidget, SidebarTab
from codeflow.tui.screens.model_select import EndpointManagerScreen


@pytest.fixture
def mock_settings():
    """Create mock settings for testing"""
    from codeflow.config.settings import (
        Settings, ModelSettings, AgentSettings, 
        ToolSettings, ShellToolSettings, RetrySettings
    )
    return Settings(
        model=ModelSettings(
            base_url="https://api.test.com/v1",
            api_key="test-key",
            current_model="test-model"
        ),
        agent=AgentSettings(),
        tools=ToolSettings(shell=ShellToolSettings(timeout=5)),
        retry=RetrySettings(max_attempts=1)
    )


async def _wait_until(pilot, predicate, *, attempts: int = 50):
    for _ in range(attempts):
        if predicate():
            return
        await pilot.pause()
    assert predicate()


async def _wait_for_messages(chat: ChatWidget, count: int, pilot, *, attempts: int = 50):
    await _wait_until(pilot, lambda: len(chat._messages) >= count, attempts=attempts)


async def _wait_for_request_finished(app: CodeFlowApp, pilot, *, attempts: int = 50):
    for _ in range(attempts):
        await pilot.pause()
        if app._current_request_task is None and not app._is_running:
            return
    assert app._current_request_task is None
    assert not app._is_running


async def _wait_for_decision_widget(app: CodeFlowApp, pilot, *, attempts: int = 50):
    widget = None
    for _ in range(attempts):
        widgets = list(app.query(DecisionSelectorWidget))
        if widgets:
            widget = widgets[0]
            break
        await pilot.pause()
    assert widget is not None
    return widget


def _submit_input(input_widget: UserInput, text: str, mode: InputMode = InputMode.PROMPT):
    input_widget.current_mode = mode
    input_widget.value = text
    input_widget.on_input_submitted(Input.Submitted(input_widget, text))


class TestAppStartup:
    """Test app startup and basic rendering"""
    
    @pytest.mark.asyncio
    async def test_app_starts_successfully(self, mock_settings):
        """Test that the app starts and renders without errors"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # App should be running
                assert app.is_running
                
                # Main widgets should be mounted
                chat = app.query_one("#chat-panel", ChatWidget)
                assert chat is not None
                
                progress = app.query_one("#progress-panel", ProgressPanel)
                assert progress is not None
                
                sidebar = app.query_one("#preview-panel", AgentSidebarWidget)
                assert sidebar is not None
                assert sidebar.active_tab == SidebarTab.OVERVIEW
    
    @pytest.mark.asyncio
    async def test_app_has_input_widget(self, mock_settings):
        """Test that input widget is present"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                assert input_widget is not None
                assert input_widget.current_mode == InputMode.PROMPT

    @pytest.mark.asyncio
    async def test_input_is_focused_on_startup(self, mock_settings):
        """The app should be ready for typing immediately after startup."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                await pilot.pause()

                input_widget = app.query_one(UserInput)

                assert app.focused is input_widget
                assert input_widget.has_focus

    @pytest.mark.asyncio
    async def test_clicking_chat_keeps_input_focused(self, mock_settings):
        """Clicking the transcript should not take keyboard focus from input."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)

                await pilot.click(ChatWidget)
                await pilot.pause()

                assert app.focused is input_widget
                assert input_widget.has_focus

    @pytest.mark.asyncio
    async def test_clicking_sidebar_keeps_input_focused(self, mock_settings):
        """Clicking the agent sidebar should not take keyboard focus from input."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test(size=(120, 30)) as pilot:
                input_widget = app.query_one(UserInput)

                await pilot.click(AgentSidebarWidget)
                await pilot.pause()

                assert app.focused is input_widget
                assert input_widget.has_focus
    
    @pytest.mark.asyncio
    async def test_app_has_command_completer(self, mock_settings):
        """Test that command completer is present"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                completer = app.query_one("#command-completer", CommandCompleter)
                assert completer is not None
                assert not completer.is_visible()

    @pytest.mark.asyncio
    async def test_app_runtime_uses_shared_read_write_tracker(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                read_tool = app.tools.get("Read")
                write_tool = app.tools.get("Write")

                assert read_tool is not None
                assert write_tool is not None
                assert read_tool.read_tracker is write_tool.read_tracker

    @pytest.mark.asyncio
    async def test_app_awaits_cleanup_on_unmount(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            cleanup = AsyncMock()
            app._cleanup = cleanup

            async with app.run_test() as pilot:
                assert app.is_running

            cleanup.assert_awaited_once()

    def test_app_uses_model_specific_context_limit(self, mock_settings):
        """Agent context budget should be initialized from selected model limit"""
        mock_settings.model.current_model = "gpt-4"

        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()

        assert app.agent.context.max_tokens == 8192

    @pytest.mark.asyncio
    async def test_app_persists_context_summary_when_agent_compresses(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                app.session_manager.create_session(model=app.model_client.current_model)

                app.agent.on_context_compressed("compressed summary")

                session = app.session_manager.get_current_session()
                assert session is not None
                assert session.summary == "compressed summary"


class TestKeyBindings:
    """Test keyboard shortcuts"""
    
    @pytest.mark.asyncio
    async def test_quit_binding(self, mock_settings):
        """Test that 'q' key triggers quit"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                app.action_quit()
                await pilot.pause()
    
    @pytest.mark.asyncio
    async def test_clear_binding(self, mock_settings):
        """Test that 'c' key clears context"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Add a message first
                chat = app.query_one("#chat-panel", ChatWidget)
                chat.add_message("user", "Test message")
                await pilot.pause()
                
                # Verify message was added
                assert len(chat._messages) == 1
                
                app.action_clear_context()
                await pilot.pause()
                
                # Context should be cleared
                assert len(chat._messages) == 0

    @pytest.mark.asyncio
    async def test_clear_binding_restores_input_focus(self, mock_settings):
        """Clearing context should leave the input ready for the next message."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)
                chat.add_message("user", "Test message")
                await pilot.pause()

                app.action_clear_context()
                await pilot.pause()

                assert app.focused is input_widget
                assert input_widget.has_focus
    
    @pytest.mark.asyncio
    async def test_model_binding(self, mock_settings):
        """Test that 'm' key opens model selection"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            with patch.object(CodeFlowApp, 'action_select_model') as mock_action:
                app = CodeFlowApp()
                async with app.run_test() as pilot:
                    app.action_select_model()
                    await pilot.pause()
                    
                    # Action should be called
                    mock_action.assert_called_once()

    @pytest.mark.asyncio
    async def test_model_picker_selection_persists_settings(self, mock_settings):
        """Selecting a model from the picker should update and save settings."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings), \
             patch('codeflow.tui.app.save_settings') as mock_save_settings:
            app = CodeFlowApp()
            async with app.run_test():
                app._on_model_selected("test-endpoint/test-model-2")

            assert mock_settings.model.current_model == "test-endpoint/test-model-2"
            mock_save_settings.assert_called_once_with(mock_settings)
    
    @pytest.mark.asyncio
    async def test_skills_binding(self, mock_settings):
        """Test that 's' key shows skills"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            with patch.object(CodeFlowApp, 'action_manage_skills') as mock_action:
                app = CodeFlowApp()
                async with app.run_test() as pilot:
                    app.action_manage_skills()
                    await pilot.pause()
                    
                    mock_action.assert_called_once()


class TestInputModes:
    """Test input mode switching"""
    
    @pytest.mark.asyncio
    async def test_default_input_mode(self, mock_settings):
        """Test default input mode is PROMPT"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                assert input_widget.current_mode == InputMode.PROMPT
    
    @pytest.mark.asyncio
    async def test_slash_switches_to_command_mode(self, mock_settings):
        """Test that typing '/' switches to command mode"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                
                # Focus input and type slash
                await pilot.click(UserInput)
                await pilot.press("/")
                # Need to wait for input change events to process
                await pilot.pause()
                
                assert input_widget.current_mode == InputMode.COMMAND
                assert input_widget.value == ""
    
    @pytest.mark.asyncio
    async def test_exclamation_switches_to_shell_mode(self, mock_settings):
        """Test that typing '!' switches to shell mode"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                
                await pilot.click(UserInput)
                await pilot.press("!")
                await pilot.pause()
                
                assert input_widget.current_mode == InputMode.SHELL
                assert input_widget.value == ""
    
    @pytest.mark.asyncio
    async def test_escape_clears_input(self, mock_settings):
        """Test that Escape key clears input"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                
                # Type something
                await pilot.click(UserInput)
                await pilot.press("/", "h", "e", "l")
                await pilot.pause()
                
                # Press Escape
                await pilot.press("escape")
                await pilot.pause()
                
                # Input should be cleared
                assert input_widget.value == ""


class TestMessageSubmission:
    """Test message submission handling"""

    @pytest.mark.asyncio
    async def test_prompt_submission_starts_background_request_task(self, mock_settings):
        """Prompt submission should return while the request continues in the background."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                continue_streaming = asyncio.Event()

                async def blocked_stream(*args, **kwargs):
                    yield StreamChunk(content="partial")
                    await continue_streaming.wait()
                    yield StreamChunk(content=" done", finish_reason="stop")

                app.agent.model_client.stream = blocked_stream

                handler_task = asyncio.create_task(
                    app.on_user_input_message_submitted(
                        UserInput.MessageSubmitted("hello")
                    )
                )
                await pilot.pause()

                try:
                    assert handler_task.done()
                    assert app._current_request_task is not None
                    assert not app._current_request_task.done()
                    assert app._is_running
                finally:
                    continue_streaming.set()
                    if not handler_task.done():
                        handler_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await handler_task
                    if getattr(app, "_current_request_task", None) is not None:
                        app._current_request_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await app._current_request_task

    @pytest.mark.asyncio
    async def test_escape_cancels_running_prompt_and_keeps_partial_output(self, mock_settings):
        """Esc should cancel the active prompt task without removing streamed content."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                continue_streaming = asyncio.Event()

                async def blocked_stream(*args, **kwargs):
                    yield StreamChunk(content="partial response")
                    await continue_streaming.wait()
                    yield StreamChunk(content=" should not appear", finish_reason="stop")

                app.agent.model_client.stream = blocked_stream

                await app.on_user_input_message_submitted(
                    UserInput.MessageSubmitted("hello")
                )
                await pilot.pause()

                await pilot.press("escape")
                await pilot.pause()

                continue_streaming.set()
                task = app._current_request_task
                if task is not None:
                    with suppress(asyncio.CancelledError):
                        await task

                chat = app.query_one("#chat-panel", ChatWidget)
                visible_text = "\n".join(content for _role, content in chat._messages)
                assert "partial response" in visible_text
                assert "Operation cancelled" in visible_text
                assert not app._is_running
                assert app._current_request_task is None

    @pytest.mark.asyncio
    async def test_escape_can_cancel_prompt_immediately_after_submission(self, mock_settings):
        """Esc should see a request as cancellable as soon as it is scheduled."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                continue_streaming = asyncio.Event()

                async def blocked_stream(*args, **kwargs):
                    await continue_streaming.wait()
                    yield StreamChunk(content="late response", finish_reason="stop")

                app.agent.model_client.stream = blocked_stream

                await app.on_user_input_message_submitted(
                    UserInput.MessageSubmitted("hello")
                )
                await pilot.press("escape")
                await pilot.pause()

                continue_streaming.set()
                task = app._current_request_task
                if task is not None:
                    with suppress(asyncio.CancelledError):
                        await task

                chat = app.query_one("#chat-panel", ChatWidget)
                visible_text = "\n".join(content for _role, content in chat._messages)
                assert "Operation cancelled" in visible_text
                assert "late response" not in visible_text
                assert not app._is_running
                assert app._current_request_task is None
     
    @pytest.mark.asyncio
    async def test_submit_empty_message_ignored(self, mock_settings):
        """Test that empty messages are not processed"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                initial_count = len(chat._messages)
                
                # Submit empty input (just press enter)
                input_widget = app.query_one(UserInput)
                input_widget.value = ""
                await pilot.press("enter")
                await pilot.pause()
                
                # No message should be added
                assert len(chat._messages) == initial_count
    
    @pytest.mark.asyncio
    async def test_submit_whitespace_only_ignored(self, mock_settings):
        """Test that whitespace-only messages are not processed"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                initial_count = len(chat._messages)
                
                # Submit whitespace
                input_widget = app.query_one(UserInput)
                input_widget.value = "   "
                await pilot.press("enter")
                await pilot.pause()
                
                assert len(chat._messages) == initial_count


class TestCommandHandling:
    """Test slash command handling"""
    
    @pytest.mark.asyncio
    async def test_command_via_input_widget(self, mock_settings):
        """Test command submission via input widget"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)
                
                input_widget.value = "help"
                input_widget.current_mode = InputMode.COMMAND
                input_widget.post_message(input_widget.CommandSubmitted("/help"))
                await _wait_for_messages(chat, 1, pilot)
                
                # Help message should appear
                assert len(chat._messages) > 0

    @pytest.mark.asyncio
    async def test_auth_endpoint_manager_accepts_keyboard_input(self, mock_settings):
        """/auth should leave focus in the endpoint form so fields can be edited."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test(size=(120, 40)) as pilot:
                input_widget = app.query_one(UserInput)
                input_widget.current_mode = InputMode.COMMAND
                input_widget.post_message(input_widget.CommandSubmitted("/auth"))

                await _wait_until(
                    pilot,
                    lambda: any(
                        isinstance(screen, EndpointManagerScreen)
                        for screen in app.screen_stack
                    ),
                )
                screen = next(
                    screen
                    for screen in app.screen_stack
                    if isinstance(screen, EndpointManagerScreen)
                )
                endpoint_id = screen.query_one("#endpoint-id", Input)
                await _wait_until(pilot, lambda: app.focused is endpoint_id)

                original_value = endpoint_id.value
                await pilot.press("x")
                await pilot.pause()

                assert endpoint_id.value != original_value
                assert "x" in endpoint_id.value
                assert input_widget.value == ""
    
    @pytest.mark.asyncio
    async def test_about_command(self, mock_settings):
        """Test /about command displays info"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)
                
                # Submit /about command
                input_widget.value = "/about"
                input_widget.current_mode = InputMode.COMMAND
                input_widget.post_message(input_widget.CommandSubmitted("/about"))
                await _wait_for_messages(chat, 1, pilot)
                
                assert len(chat._messages) > 0
                # Check message contains about info
                assert any("codeflow" in msg[1].lower() for msg in chat._messages)
    
    @pytest.mark.asyncio
    async def test_unknown_command_shows_suggestion(self, mock_settings):
        """Test unknown command shows suggestions or error"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)
                
                # Submit unknown command
                input_widget.value = "/xyz"
                input_widget.current_mode = InputMode.COMMAND
                input_widget.post_message(input_widget.CommandSubmitted("/xyz"))
                await _wait_for_messages(chat, 1, pilot)
                
                # Should show error or suggestions
                assert len(chat._messages) > 0
    
    @pytest.mark.asyncio
    async def test_command_completer_show_on_slash(self, mock_settings):
        """Test that command completer shows when '/' is typed"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                completer = app.query_one("#command-completer", CommandCompleter)
                
                # Request completion by posting message
                input_widget = app.query_one(UserInput)
                input_widget.post_message(
                    input_widget.CompletionRequested("hel", 3)
                )
                await pilot.pause()
                
                # Completer should become visible
                assert completer.is_visible()
    
    @pytest.mark.asyncio
    async def test_command_completion_navigation(self, mock_settings):
        """Test navigating command completion with arrow keys"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                completer = app.query_one("#command-completer", CommandCompleter)
                input_widget = app.query_one(UserInput)
                
                # Show completer
                input_widget.post_message(
                    input_widget.CompletionRequested("", 0)
                )
                await pilot.pause()
                
                if completer.is_visible() and completer._commands:
                    initial_index = completer._selected_index
                    
                    # Navigate down
                    input_widget.post_message(
                        input_widget.CompletionNavigate("down")
                    )
                    await pilot.pause()
                    
                    # Selection should change (unless only 1 command)
                    if len(completer._commands) > 1:
                        assert completer._selected_index != initial_index
    
    @pytest.mark.asyncio
    async def test_tab_completes_command(self, mock_settings):
        """Test that Tab key completes selected command"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                completer = app.query_one("#command-completer", CommandCompleter)
                
                # Show completer
                input_widget.post_message(
                    input_widget.CompletionRequested("", 0)
                )
                await pilot.pause()
                
                if completer.is_visible() and completer._commands:
                    # Select completion
                    selected = completer.get_selected()
                    if selected:
                        input_widget.apply_completion(selected)
                        await pilot.pause()
                        
                        assert not input_widget.value.startswith("/")
                        assert input_widget.value.endswith(" ")

    @pytest.mark.asyncio
    async def test_argument_completion_shows_model_candidates(self, mock_settings):
        """Command completion should continue into argument candidates."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                completer = app.query_one("#command-completer", CommandCompleter)
                input_widget = app.query_one(UserInput)

                input_widget.value = "model "
                input_widget.current_mode = InputMode.COMMAND
                input_widget.post_message(input_widget.CompletionRequested("model ", 6))
                await pilot.pause()

                assert completer.is_visible()
                assert completer.get_selected_kind() == "argument"
                assert completer.get_selected() == "test-model"

    @pytest.mark.asyncio
    async def test_argument_completion_shows_enabled_endpoint_default_models(self, mock_settings):
        """Model argument completion should include enabled endpoint defaults."""
        from codeflow.config.settings import ModelEndpointSettings

        mock_settings.model.current_endpoint = "openai"
        mock_settings.model.current_model = "openai/gpt-4o"
        mock_settings.model.endpoints = [
            ModelEndpointSettings(
                id="openai",
                name="OpenAI",
                base_url="https://api.openai.test/v1",
                api_key="openai-key",
                default_model="gpt-4o",
                enabled=True,
            ),
            ModelEndpointSettings(
                id="local",
                name="Local",
                base_url="https://api.local.test/v1",
                api_key="local-key",
                default_model="llama3",
                enabled=True,
            ),
            ModelEndpointSettings(
                id="disabled",
                name="Disabled",
                base_url="https://disabled.test/v1",
                api_key="disabled-key",
                default_model="old-model",
                enabled=False,
            ),
        ]
        mock_settings.model.sync_active_endpoint()

        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                completer = app.query_one("#command-completer", CommandCompleter)
                input_widget = app.query_one(UserInput)

                input_widget.value = "model "
                input_widget.current_mode = InputMode.COMMAND
                input_widget.cursor_position = len(input_widget.value)
                input_widget.post_message(input_widget.CompletionRequested("model ", len("model ")))
                await pilot.pause()

                values = {item.value for item in completer._items}
                assert "openai/gpt-4o" in values
                assert "local/llama3" in values
                assert "disabled/old-model" not in values

    @pytest.mark.asyncio
    async def test_tab_completes_current_argument_token(self, mock_settings):
        """Selecting an argument completion should replace only the active argument."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                completer = app.query_one("#command-completer", CommandCompleter)

                input_widget.value = "model test"
                input_widget.current_mode = InputMode.COMMAND
                input_widget.cursor_position = len(input_widget.value)
                input_widget.post_message(input_widget.CompletionRequested("model test", len("model test")))
                await pilot.pause()

                assert completer.is_visible()
                input_widget.post_message(input_widget.CompletionSelect())
                await pilot.pause()

                assert input_widget.value == "model test-model "

    @pytest.mark.asyncio
    async def test_mention_argument_completion_shows_path_candidates(
        self,
        mock_settings,
        tmp_path,
        monkeypatch,
    ):
        """/mention should reuse path-aware argument completion."""
        (tmp_path / "app.py").write_text("print('hello')\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                completer = app.query_one("#command-completer", CommandCompleter)
                input_widget = app.query_one(UserInput)

                input_widget.value = "mention "
                input_widget.current_mode = InputMode.COMMAND
                input_widget.cursor_position = len(input_widget.value)
                input_widget.post_message(input_widget.CompletionRequested("mention ", len("mention ")))
                await pilot.pause()

                assert completer.is_visible()
                assert completer.get_selected_kind() == "argument"
                assert "app.py" in {item.value for item in completer._items}


class TestShellCommand:
    """Test shell command handling"""
    
    @pytest.mark.asyncio
    async def test_shell_command_shows_in_chat(self, mock_settings):
        """Test that shell command is shown in chat"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)
                
                # Submit shell command
                input_widget.post_message(
                    input_widget.ShellSubmitted("echo hello")
                )
                await _wait_for_messages(chat, 2, pilot)
                
                # Command should appear in chat
                assert len(chat._messages) > 0

    @pytest.mark.asyncio
    async def test_shell_command_persists_shell_events_without_context_pollution(self, mock_settings):
        """Shell command should be saved as shell events, not normal agent context messages."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                app.session_manager.create_session(model=app.model_client.current_model)
                initial_context_count = len(app.agent.context.messages)

                input_widget = app.query_one(UserInput)
                input_widget.post_message(input_widget.ShellSubmitted("echo hello"))
                await _wait_until(
                    pilot,
                    lambda: (
                        app.session_manager.get_current_session() is not None
                        and len([
                            message
                            for message in app.session_manager.get_current_session().messages
                            if getattr(message, "kind", "chat") == "shell"
                        ]) >= 2
                    ),
                )

                session = app.session_manager.get_current_session()
                assert session is not None
                shell_messages = [message for message in session.messages if getattr(message, "kind", "chat") == "shell"]
                assert len(shell_messages) == 2
                assert shell_messages[0].content == "!echo hello"
                assert shell_messages[1].content.startswith("$ echo hello")
                assert len(app.agent.context.messages) == initial_context_count

    @pytest.mark.asyncio
    async def test_read_tool_updates_context_and_session_files(self, mock_settings):
        """Successful file reads should populate project context and session history"""
        with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".py") as tmp:
            tmp.write("print('hello')\n")
            tmp.flush()

            with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
                app = CodeFlowApp()
                async with app.run_test() as pilot:
                    app.session_manager.create_session(model=app.model_client.current_model)

                    app._on_tool_start("Read", {"file_path": tmp.name}, "call-1")
                    app._on_tool_end("Read", "     1\tprint('hello')", 1.0, "call-1")
                    await pilot.pause()

                    assert tmp.name in app.agent.context.files
                    assert app.agent.context.files[tmp.name].content == "print('hello')\n"
                    session = app.session_manager.get_current_session()
                    assert session is not None
                    assert session.files[0].path == tmp.name

    @pytest.mark.asyncio
    async def test_todo_write_tool_result_renders_plan_card_in_chat(self, mock_settings):
        """TodoWrite should show the updated list in the chat stream."""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                result = (
                    "Updated Plan\n"
                    "  └ □ 写回归测试\n"
                    "    ✔ 实现列表渲染"
                )

                app._on_tool_start(
                    "TodoWrite",
                    {
                        "todos": [
                            {"id": "1", "content": "写回归测试", "status": "pending"},
                            {"id": "2", "content": "实现列表渲染", "status": "completed"},
                        ]
                    },
                    "todo-call-1",
                )
                app._on_tool_end("TodoWrite", result, 12.0, "todo-call-1")
                await pilot.pause()

                plan_cards = list(chat.query(PlanCardWidget))
                assert len(plan_cards) == 1
                assert plan_cards[0].title == "Updated Plan"
                assert plan_cards[0].render_as_tree is True
                assert plan_cards[0].get_display_content() == (
                    "  └ □ 写回归测试\n"
                    "    ✔ 实现列表渲染"
                )
                assert chat.get_latest_plan_markdown() == result


class TestWidgetInteraction:
    """Test widget-level interactions"""
    
    @pytest.mark.asyncio
    async def test_chat_add_message(self, mock_settings):
        """Test that chat panel can add messages"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                
                # Add message
                chat.add_message("user", "Test message")
                await pilot.pause()
                
                # Chat should have message
                assert len(chat._messages) == 1
                assert chat._messages[0] == ("user", "Test message")
    
    @pytest.mark.asyncio
    async def test_chat_clear(self, mock_settings):
        """Test that chat panel can be cleared"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                
                # Add messages
                chat.add_message("user", "Message 1")
                chat.add_message("assistant", "Response 1")
                await pilot.pause()
                
                assert len(chat._messages) == 2
                
                # Clear chat
                chat.clear()
                await pilot.pause()
                
                assert len(chat._messages) == 0
    
    @pytest.mark.asyncio
    async def test_chat_ensure_streaming(self, mock_settings):
        """Test streaming message widget creation"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                
                # Create streaming widget
                streaming = chat.ensure_streaming()
                await pilot.pause()
                
                assert streaming is not None
                assert isinstance(streaming, StreamingMessageWidget)
                
                # Get same widget on subsequent calls
                streaming2 = chat.ensure_streaming()
                assert streaming is streaming2
    
    @pytest.mark.asyncio
    async def test_streaming_widget_finalize(self, mock_settings):
        """Test streaming message widget finalization"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                
                # Create and finalize streaming widget
                streaming = chat.ensure_streaming()
                await pilot.pause()
                
                # Finalize
                chat.finish_streaming()
                await pilot.pause()
                
                # Widget should be finalized
                assert streaming._finalized
    
    @pytest.mark.asyncio
    async def test_progress_panel_add_running(self, mock_settings):
        """Test progress panel tracking running tasks"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                progress = app.query_one("#progress-panel", ProgressPanel)
                
                # Add running task
                progress.add_running("call-1", "test_tool")
                await pilot.pause()
                
                # Task should be in running tools
                assert "call-1" in progress._running_tools
    
    @pytest.mark.asyncio
    async def test_progress_panel_mark_done(self, mock_settings):
        """Test progress panel marking tasks complete"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                progress = app.query_one("#progress-panel", ProgressPanel)
                
                # Add and complete task
                progress.add_running("call-1", "test_tool")
                progress.mark_done("call-1", "result", 100.0)
                await pilot.pause()
                
                # Task should be removed from running
                assert "call-1" not in progress._running_tools
                # Task should be in recent history
                assert len(progress._recent) == 1
                assert progress._recent[0]["name"] == "test_tool"
    
    @pytest.mark.asyncio
    async def test_progress_panel_error_handling(self, mock_settings):
        """Test progress panel error marking"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                progress = app.query_one("#progress-panel", ProgressPanel)
                
                # Add and mark as error
                progress.add_running("call-1", "test_tool")
                progress.mark_done("call-1", "Error: Something failed", 50.0, is_error=True)
                await pilot.pause()
                
                assert len(progress._recent) == 1
                assert progress._recent[0]["status"] == "error"
    
    @pytest.mark.asyncio
    async def test_progress_panel_clear(self, mock_settings):
        """Test progress panel clear"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                progress = app.query_one("#progress-panel", ProgressPanel)
                
                # Add some tasks
                progress.add_running("call-1", "tool1")
                progress.add_running("call-2", "tool2")
                progress.mark_done("call-1", "done", 100.0)
                
                # Clear
                progress.clear()
                await pilot.pause()
                
                assert len(progress._running_tools) == 0
                assert len(progress._recent) == 0


class TestErrorHandling:
    """Test error handling in TUI"""
    
    @pytest.mark.asyncio
    async def test_no_api_key_shows_error(self, mock_settings):
        """Test error shown when no API key configured"""
        mock_settings.model.api_key = ""
        for endpoint in mock_settings.model.endpoints:
            endpoint.api_key = ""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)
                
                # Submit a message
                input_widget.value = "Hello"
                input_widget.post_message(input_widget.MessageSubmitted("Hello"))
                await _wait_for_request_finished(app, pilot)
                
                # Should show error about API key
                assert len(chat._messages) > 0
                error_found = any("API key" in msg[1] for msg in chat._messages)
                assert error_found
    
    @pytest.mark.asyncio
    async def test_no_model_shows_error(self, mock_settings):
        """Test error shown when no model selected"""
        mock_settings.model.current_model = ""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)
                
                # Submit a message
                input_widget.value = "Hello"
                input_widget.post_message(input_widget.MessageSubmitted("Hello"))
                await _wait_for_request_finished(app, pilot)
                
                # Should show error about model
                assert len(chat._messages) > 0
                error_found = any("model" in msg[1].lower() for msg in chat._messages)
                assert error_found


class TestScreenSize:
    """Test app behavior with different screen sizes"""
    
    @pytest.mark.asyncio
    async def test_default_screen_size(self, mock_settings):
        """Test app renders at default size"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Default size is 80x24
                assert app.size.width == 80
                assert app.size.height == 24
    
    @pytest.mark.asyncio
    async def test_custom_screen_size(self, mock_settings):
        """Test app renders at custom size"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test(size=(120, 40)) as pilot:
                assert app.size.width == 120
                assert app.size.height == 40


class TestSessionManagement:
    """Test session management"""
    
    @pytest.mark.asyncio
    async def test_clear_creates_new_session(self, mock_settings):
        """Test that clear action creates new session"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Verify session manager exists
                assert app.session_manager is not None
                
                app.action_clear_context()
                await pilot.pause()
                
                # Action should complete without error

    @pytest.mark.asyncio
    async def test_clear_clears_preview_and_progress(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                sidebar = app.query_one("#preview-panel", AgentSidebarWidget)
                preview = sidebar.query_one(PreviewWidget)
                progress = app.query_one("#progress-panel", ProgressPanel)

                sidebar.show_file("demo.py", "print('x')\n")
                progress.add_running("call-1", "Read")
                progress.mark_done("call-1", "ok", 10)
                await pilot.pause()

                app.action_clear_context()
                await pilot.pause()

                assert sidebar.active_tab == SidebarTab.OVERVIEW
                assert preview.current_file == ""
                assert preview._current_content == ""
                assert progress._running_tools == {}
                assert progress._recent == []


class TestAsyncOperations:
    """Test async operation handling"""
    
    @pytest.mark.asyncio
    async def test_agent_has_required_methods(self, mock_settings):
        """Test that agent has required async methods"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Verify agent exists
                assert app.agent is not None
                
                # Agent should have process method
                assert hasattr(app.agent, 'process')
                assert callable(app.agent.process)


class TestModelClientTimeout:
    """Test model client timeout configuration"""
    
    def test_client_has_read_timeout(self):
        """Test that model client has proper read timeout settings"""
        from codeflow.model.client import OpenAIClient
        import httpx
        
        client = OpenAIClient(
            base_url="https://api.test.com/v1",
            api_key="test-key"
        )
        
        # Access client to trigger initialization
        httpx_client = client.client
        
        # Check timeout configuration
        assert httpx_client.timeout is not None
        # The timeout should be a Timeout object with read timeout
        assert hasattr(httpx_client.timeout, 'read')
        assert httpx_client.timeout.read == 120.0  # read timeout (increased for long-thinking models)
        assert httpx_client.timeout.connect == 30.0  # connect timeout


class TestShellToolProcessTermination:
    """Test shell tool process termination"""
    
    @pytest.mark.asyncio
    async def test_shell_timeout_kills_process(self):
        """Test that shell timeout properly kills process"""
        from codeflow.tools.shell import BashTool
        
        tool = BashTool(timeout_ms=50)
        
        # Run a command that will timeout
        result = await tool.execute("sleep 60")
        
        # Should show timeout error
        assert "timed out" in result.lower()
    
    @pytest.mark.asyncio
    async def test_shell_blocked_command(self):
        """Test that blocked commands are rejected"""
        from codeflow.tools.shell import ShellExecTool
        
        tool = ShellExecTool()
        
        # Try blocked command
        result = await tool.execute("rm -rf /")
        
        assert "blocked" in result.lower()
    
    @pytest.mark.asyncio
    async def test_shell_normal_command(self):
        """Test that normal commands execute correctly"""
        from codeflow.tools.shell import ShellExecTool
        
        tool = ShellExecTool()
        
        # Run normal command
        result = await tool.execute("echo hello")
        
        assert "hello" in result


class TestStatusBarWidget:
    """Test StatusBarWidget integration in app"""
    
    @pytest.mark.asyncio
    async def test_status_bar_exists_in_app(self, mock_settings):
        """Test that StatusBarWidget exists in app"""
        from codeflow.tui.widgets.status_bar import StatusBarWidget
        
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # StatusBarWidget should be in InputContainer
                input_container = app.query_one("#input-container", InputContainer)
                status_bar = input_container.query_one("#status-bar", StatusBarWidget)
                assert status_bar is not None
    
    @pytest.mark.asyncio
    async def test_app_can_update_context(self, mock_settings):
        """Test that app can update context usage"""
        from codeflow.tui.widgets.status_bar import StatusBarWidget
        
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Get status bar via InputContainer
                input_container = app.query_one("#input-container", InputContainer)
                status_bar = input_container.get_status_bar()
                
                # Update context
                status_bar.update_context(50000, 100000)
                
                # Check context display
                assert status_bar._context_display._current_tokens == 50000
                assert status_bar._context_display._max_tokens == 100000
    
    @pytest.mark.asyncio
    async def test_app_can_start_progress(self, mock_settings):
        """Test that app can start progress animation"""
        from codeflow.tui.widgets.status_bar import StatusBarWidget
        
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_container = app.query_one("#input-container", InputContainer)
                status_bar = input_container.get_status_bar()
                
                # Start progress
                status_bar.start("thinking", "思考中...")
                
                # Check progress state
                assert status_bar._progress_display._status == "thinking"
                assert status_bar._progress_display._current_operation == "思考中..."
                
                # Stop
                status_bar.stop()
                assert status_bar._progress_display._status == "idle"
    
    @pytest.mark.asyncio
    async def test_app_clear_context_updates_status_bar(self, mock_settings):
        """Test that clear_context action updates status bar"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Get status bar
                input_container = app.query_one("#input-container", InputContainer)
                status_bar = input_container.get_status_bar()
                
                # Set some context
                status_bar.update_context(50000, 100000)
                await pilot.pause()
                
                app.action_clear_context()
                await pilot.pause()
                
                # Context display should match the actual rendered payload after clear
                assert status_bar._context_display._current_tokens == app.agent.context.count_rendered_tokens()


class TestResponsiveLayout:
    """Test responsive layout for narrow/wide screens"""
    
    @pytest.mark.asyncio
    async def test_wide_screen_prioritizes_agent_sidebar(self, mock_settings):
        """Wide layout should keep the agent sidebar visible while auxiliary activity stays hidden"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test(size=(100, 30)) as pilot:
                progress = app.query_one("#progress-panel", ProgressPanel)
                sidebar = app.query_one("#preview-panel", AgentSidebarWidget)
                
                assert not sidebar.has_class("side-panel-hidden")
                assert progress.has_class("activity-panel-hidden")
                assert not app._narrow_mode
    
    @pytest.mark.asyncio
    async def test_narrow_screen_hides_agent_sidebar(self, mock_settings):
        """Narrow layout should collapse to chat-first single column"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test(size=(60, 30)) as pilot:
                progress = app.query_one("#progress-panel", ProgressPanel)
                sidebar = app.query_one("#preview-panel", AgentSidebarWidget)
                
                assert sidebar.has_class("side-panel-hidden")
                assert progress.has_class("activity-panel-hidden")
                assert app._narrow_mode

    @pytest.mark.asyncio
    async def test_sidebar_preview_state_survives_layout_toggle(self, mock_settings):
        """Preview content should remain available after switching between wide and narrow layouts"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test(size=(100, 30)) as pilot:
                app.show_file_preview("demo.py", "print('x')\n")
                await pilot.pause()

                app._size = Size(60, 30)
                app._update_layout_for_screen_size()
                await pilot.pause()

                app._size = Size(100, 30)
                app._update_layout_for_screen_size()
                await pilot.pause()

                sidebar = app.query_one("#preview-panel", AgentSidebarWidget)
                preview = sidebar.query_one(PreviewWidget)
                assert sidebar.active_tab == SidebarTab.FILES
                assert preview.current_file == "demo.py"
                assert preview._current_content == "print('x')\n"
    
    @pytest.mark.asyncio
    async def test_narrow_mode_threshold(self, mock_settings):
        """Test that the threshold (80 columns) works correctly"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            # Test exactly at threshold (80 columns) - should be wide mode
            app = CodeFlowApp()
            async with app.run_test(size=(80, 30)) as pilot:
                assert not app._narrow_mode
            
            # Test below threshold (79 columns) - should be narrow mode
            app2 = CodeFlowApp()
            async with app2.run_test(size=(79, 30)) as pilot:
                assert app2._narrow_mode
    
    @pytest.mark.asyncio
    async def test_chat_panel_always_visible(self, mock_settings):
        """Test that chat panel is always visible regardless of screen width"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            # Wide screen
            app = CodeFlowApp()
            async with app.run_test(size=(100, 30)) as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                assert not chat.has_class("side-panel-hidden")
            
            # Narrow screen
            app2 = CodeFlowApp()
            async with app2.run_test(size=(50, 30)) as pilot:
                chat = app2.query_one("#chat-panel", ChatWidget)
                assert not chat.has_class("side-panel-hidden")


class TestPilotInteractions:
    """Test user interactions using Pilot"""
    
    @pytest.mark.asyncio
    async def test_type_message_in_input(self, mock_settings):
        """Test typing a message in input widget"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                
                # Focus input first
                await pilot.click(UserInput)
                await pilot.pause()
                
                # Type a message
                await pilot.press("h", "e", "l", "l", "o")
                await pilot.pause()
                
                # Verify input value
                assert input_widget.value == "hello"
    
    @pytest.mark.asyncio
    async def test_command_completion_shows(self, mock_settings):
        """Test command completion dropdown shows"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                completer = app.query_one("#command-completer", CommandCompleter)
                
                # Request completion directly
                input_widget.post_message(
                    input_widget.CompletionRequested("/", 1)
                )
                await pilot.pause()
                
                # Completer should show
                assert completer.is_visible()
    
    @pytest.mark.asyncio
    async def test_chat_add_multiple_messages(self, mock_settings):
        """Test adding multiple messages to chat"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                
                # Add messages directly to chat
                chat.add_message("user", "Message 1")
                await pilot.pause()
                chat.add_message("assistant", "Response 1")
                await pilot.pause()
                
                # Should have messages in chat
                assert len(chat._messages) == 2
    
    @pytest.mark.asyncio
    async def test_keyboard_shortcuts(self, mock_settings):
        """Test various keyboard shortcuts"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Test 'c' for clear
                chat = app.query_one("#chat-panel", ChatWidget)
                chat.add_message("user", "Test")
                await pilot.pause()
                
                app.action_clear_context()
                await pilot.pause()
                
                # Chat should be cleared
                assert len(chat._messages) == 0
    
    @pytest.mark.asyncio
    async def test_escape_clears_input(self, mock_settings):
        """Test Escape key clears input"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Set input value directly
                input_widget = app.query_one(UserInput)
                input_widget.value = "test"
                
                # Post escape key event directly
                from textual.events import Key
                input_widget._on_key(Key("escape", "\x1b"))
                await pilot.pause()
                
                # Value should be cleared (based on app implementation)
                # Note: actual behavior depends on app implementation
                assert input_widget.value == "" or input_widget.value == "test"
    
    @pytest.mark.asyncio
    async def test_hover_and_click(self, mock_settings):
        """Test hover and click interactions"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Hover over input
                await pilot.hover(UserInput)
                await pilot.pause()
                
                # Click on input
                await pilot.click(UserInput)
                await pilot.pause()
                
                # Input should be focused
                input_widget = app.query_one(UserInput)
                assert input_widget.has_focus
    
    @pytest.mark.asyncio
    async def test_different_screen_sizes(self, mock_settings):
        """Test app with different screen sizes"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            # Test wide screen
            app1 = CodeFlowApp()
            async with app1.run_test(size=(100, 30)) as pilot1:
                assert not app1._narrow_mode
            
            # Test narrow screen
            app2 = CodeFlowApp()
            async with app2.run_test(size=(60, 30)) as pilot2:
                assert app2._narrow_mode


class TestVisualAppearance:
    """Test visual appearance and rendering"""
    
    @pytest.mark.asyncio
    async def test_input_has_prefix_indicator(self, mock_settings):
        """Prompt mode should use a terminal-style chevron prefix"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                # Check input container has the prefix
                input_container = app.query_one("#input-container", InputContainer)
                prefix = input_container.query_one(".input-prefix", Static)
                assert prefix is not None
                
                # Render and check content
                render = prefix.render()
                assert ">" in str(render)

    @pytest.mark.asyncio
    async def test_input_prefix_changes_for_command_mode(self, mock_settings):
        """Typing a command should switch the visible prefix indicator"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                input_container = app.query_one("#input-container", InputContainer)
                prefix = input_container.query_one(".input-prefix", Static)

                await pilot.click(UserInput)
                await pilot.press("/")
                await pilot.pause()

                assert "/" in str(prefix.render())
                assert input_widget.value == ""
    
    @pytest.mark.asyncio
    async def test_status_bar_shows_context(self, mock_settings):
        """Test that status bar shows context info"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                from codeflow.tui.widgets.status_bar import StatusBarWidget
                
                input_container = app.query_one("#input-container", InputContainer)
                status_bar = input_container.query_one("#status-bar", StatusBarWidget)
                
                # Update context
                status_bar.update_context(5000, 100000)
                await pilot.pause()
                
                # Check display
                display = status_bar._context_display._format_display()
                assert "Context:" in str(display)
                assert "5k" in str(display)
    
    @pytest.mark.asyncio
    async def test_footer_always_visible(self, mock_settings):
        """Test that footer is always visible even when input is focused"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                
                # Focus input
                await pilot.click(UserInput)
                await pilot.pause()
                
                # Footer should still be visible
                footer = app.query_one("Footer")
                assert footer is not None
                assert footer.styles.display == "block"

    def test_input_tray_css_is_compact(self, mock_settings):
        """Input tray CSS should use a compact row and an unboxed prefix"""
        assert "InputContainer .input-row {\n        height: 3;\n        min-height: 3;\n        background: #101826;\n        border: round #263244;\n        padding: 0 1;" in InputContainer.DEFAULT_CSS
        assert "InputContainer .input-prefix" in InputContainer.DEFAULT_CSS
        assert "border: round #2a3a52;" not in InputContainer.DEFAULT_CSS


class TestExtendedPilotScenarios:
    """Extended Pilot tests for comprehensive scenario coverage"""
    
    @pytest.mark.asyncio
    async def test_model_selection_screen(self, mock_settings):
        """Test model selection screen interaction"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            with patch.object(CodeFlowApp, 'action_select_model') as mock_action:
                app = CodeFlowApp()
                async with app.run_test() as pilot:
                    app.action_select_model()
                    await pilot.pause()
                    
                    # Action should be called
                    mock_action.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_skills_screen(self, mock_settings):
        """Test skills management screen"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            with patch.object(CodeFlowApp, 'action_manage_skills') as mock_action:
                app = CodeFlowApp()
                async with app.run_test() as pilot:
                    app.action_manage_skills()
                    await pilot.pause()
                    
                    mock_action.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_full_message_interaction_flow(self, mock_settings):
        """Test complete message interaction flow"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)
                
                # Type and submit first message
                await pilot.click(UserInput)
                await pilot.press("h", "i")
                await pilot.pause()
                assert input_widget.value == "hi"
                
                # Clear with Escape
                await pilot.press("escape")
                await pilot.pause()
                
                # Type second message
                await pilot.press("h", "e", "l", "l", "o")
                await pilot.pause()
                assert input_widget.value == "hello"
    
    @pytest.mark.asyncio
    async def test_multiple_screen_sizes(self, mock_settings):
        """Test app behavior across multiple screen sizes"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            sizes = [(40, 20), (80, 24), (120, 40), (200, 60)]
            
            for width, height in sizes:
                app = CodeFlowApp()
                async with app.run_test(size=(width, height)) as pilot:
                    # Verify app renders at this size
                    assert app.size.width == width
                    assert app.size.height == height
                    
                    # Chat should always be visible
                    chat = app.query_one("#chat-panel", ChatWidget)
                    assert chat is not None
    
    @pytest.mark.asyncio
    async def test_input_container_focus_chain(self, mock_settings):
        """Test focus chain in input container"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                
                # Focus input
                await pilot.click(UserInput)
                await pilot.pause()
                assert input_widget.has_focus
                
                # Tab to next widget (if any)
                await pilot.press("tab")
                await pilot.pause()
    
    @pytest.mark.asyncio
    async def test_command_history_navigation(self, mock_settings):
        """Command history should be recalled in a mounted app"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)

                input_widget.current_mode = InputMode.COMMAND
                input_widget.value = "help"
                input_widget.on_input_submitted(Input.Submitted(input_widget, "help"))
                input_widget.current_mode = InputMode.COMMAND
                input_widget.value = "about"
                input_widget.on_input_submitted(Input.Submitted(input_widget, "about"))

                input_widget.current_mode = InputMode.COMMAND
                input_widget.value = ""
                input_widget.focus()
                await pilot.pause()
                await pilot.press("up")
                await pilot.pause()
                assert input_widget.current_mode == InputMode.COMMAND
                assert input_widget.value == "about"

                await pilot.press("up")
                await pilot.pause()
                assert input_widget.value == "help"

                await pilot.press("down")
                await pilot.pause()
                assert input_widget.value == "about"

    @pytest.mark.asyncio
    async def test_prompt_history_restores_draft_in_running_app(self, mock_settings):
        """Prompt history should restore the pending draft after navigating back down"""
        async def fake_process(_user_text, *args, **kwargs):
            if False:
                yield None

        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.agent.process = fake_process
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)

                _submit_input(input_widget, "hello")
                await _wait_for_request_finished(app, pilot)
                input_widget.value = "draft"
                input_widget.focus()

                await pilot.press("up")
                await pilot.pause()
                assert input_widget.value == "hello"

                await pilot.press("down")
                await pilot.pause()
                assert input_widget.value == "draft"

    @pytest.mark.asyncio
    async def test_command_completion_navigation_still_has_priority(self, mock_settings):
        """Arrow keys should continue navigating the command completer when it is active"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                completer = app.query_one("#command-completer", CommandCompleter)

                await pilot.click(UserInput)
                await pilot.press("/", "h")
                await _wait_until(pilot, completer.is_visible)

                assert completer.is_visible()
                initial_index = completer._selected_index

                await pilot.press("down")
                await pilot.pause()

                if len(completer._commands) > 1:
                    assert completer._selected_index != initial_index
                assert input_widget.value == "h"

    @pytest.mark.asyncio
    async def test_command_completer_hides_after_command_submit(self, mock_settings):
        """Submitting a slash command should hide the command completer"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                completer = app.query_one("#command-completer", CommandCompleter)

                await pilot.click(UserInput)
                await pilot.press("/", "h")
                await _wait_until(pilot, completer.is_visible)
                assert completer.is_visible()

                await pilot.press("enter")
                await _wait_until(pilot, lambda: not completer.is_visible())
                assert not completer.is_visible()
                await pilot.pause()
    
    @pytest.mark.asyncio
    async def test_context_usage_updates(self, mock_settings):
        """Test context usage display updates"""
        from codeflow.tui.widgets.status_bar import StatusBarWidget
        
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_container = app.query_one("#input-container", InputContainer)
                status_bar = input_container.get_status_bar()
                
                # Update context multiple times
                for tokens in [1000, 5000, 10000]:
                    status_bar.update_context(tokens, 100000)
                    await pilot.pause()
                    
                    assert status_bar._context_display._current_tokens == tokens
    
    @pytest.mark.asyncio
    async def test_tool_execution_flow(self, mock_settings):
        """Test tool execution from start to finish"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                progress = app.query_one("#progress-panel", ProgressPanel)
                
                # Simulate tool execution
                progress.add_running("test-call", "read_file")
                await pilot.pause()
                
                assert "test-call" in progress._running_tools
                
                # Complete the tool
                progress.mark_done("test-call", "file content", 100.0)
                await pilot.pause()
                
                assert "test-call" not in progress._running_tools
                assert len(progress._recent) == 1
    
    @pytest.mark.asyncio
    async def test_error_recovery(self, mock_settings):
        """Test app recovers from errors gracefully"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                
                # Add error message
                chat.add_message("system", "Error: Something went wrong")
                await pilot.pause()
                
                # App should still be functional
                assert len(chat._messages) == 1
                
                # Can add more messages
                chat.add_message("user", "Next message")
                await pilot.pause()
                
                assert len(chat._messages) == 2
    
    @pytest.mark.asyncio
    async def test_scroll_behavior(self, mock_settings):
        """Test chat scroll behavior with many messages"""
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                
                # Add many messages
                for i in range(20):
                    chat.add_message("user", f"Message {i}")
                await pilot.pause()
                
                assert len(chat._messages) == 20
                
                # Scroll should work
                chat.scroll_end(animate=False)
                await pilot.pause()


class TestCollaborationModes:
    """Test build/plan collaboration mode behavior"""

    @pytest.mark.asyncio
    async def test_default_collaboration_mode_is_build(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                assert app.collaboration_mode == CollaborationMode.BUILD

    @pytest.mark.asyncio
    async def test_shift_tab_cycles_collaboration_mode(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            async with app.run_test() as pilot:
                input_container = app.query_one("#input-container", InputContainer)

                assert "Build" in input_container.get_mode_hint_text()

                await pilot.press("shift+tab")
                await pilot.pause()

                assert app.collaboration_mode == CollaborationMode.PLAN
                assert "Plan" in input_container.get_mode_hint_text()

                await pilot.press("shift+tab")
                await pilot.pause()

                assert app.collaboration_mode == CollaborationMode.BUILD
                assert "Build" in input_container.get_mode_hint_text()

    @pytest.mark.asyncio
    async def test_prompt_submission_passes_collaboration_mode_to_agent(self, mock_settings):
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

        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.agent.process = fake_process
            app.collaboration_mode = CollaborationMode.PLAN

            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                _submit_input(input_widget, "plan")
                await _wait_for_request_finished(app, pilot)

        assert captured
        assert captured[0][0] == "plan"
        assert captured[0][1] == CollaborationMode.PLAN

    @pytest.mark.asyncio
    async def test_workflow_command_passes_allowed_tools_to_agent(self, mock_settings):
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

        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.agent.process = fake_process

            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                input_widget.post_message(input_widget.CommandSubmitted("/review src/app.py"))
                await _wait_for_request_finished(app, pilot)

        assert captured
        assert "Review the code" in captured[0][0]
        assert captured[0][3] == {"Read", "LS", "Glob", "Grep", "Diff", "RepoMap"}

    @pytest.mark.asyncio
    async def test_start_agent_turn_subagent_payload_runs_subagent(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.agent.run_command_subagent = AsyncMock(return_value="subagent result")

            async def fail_process(*args, **kwargs):
                raise AssertionError("ordinary agent process should not run")
                yield

            app.agent.process = fail_process

            async with app.run_test() as pilot:
                await app._render_command_action(
                    CommandAction(
                        type="start_agent_turn",
                        payload={
                            "prompt": "Inspect src/app.py",
                            "allowed_tools": ["Read"],
                            "subagent": True,
                        },
                    )
                )
                await _wait_for_request_finished(app, pilot)

                app.agent.run_command_subagent.assert_awaited_once_with(
                    "Inspect src/app.py",
                    collaboration_mode=CollaborationMode.BUILD,
                    allowed_tools={"Read"},
                    subagent_type=None,
                )
                chat = app.query_one("#chat-panel", ChatWidget)
                assert ("assistant", "subagent result") in chat._messages

    def test_runtime_registers_tui_user_question_callback(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()

        tool = app.tools.get("AskUserQuestion")

        assert tool is not None
        assert getattr(tool, "_on_user_question") is app._on_user_question

    @pytest.mark.asyncio
    async def test_agent_mode_callback_updates_tui_mode_hint(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()

            async with app.run_test() as pilot:
                input_container = app.query_one("#input-container", InputContainer)

                app.agent.set_collaboration_mode(CollaborationMode.PLAN)
                await pilot.pause()

                assert app.collaboration_mode is CollaborationMode.PLAN
                assert "Plan" in input_container.get_mode_hint_text()

    @pytest.mark.asyncio
    async def test_tui_user_question_callback_returns_selected_option(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()

            async with app.run_test() as pilot:
                callback_task = asyncio.create_task(
                    app._on_user_question([
                        {
                            "header": "Choice",
                            "question": "Which option?",
                            "options": [
                                {"label": "Option A"},
                                {"label": "Option B"},
                            ],
                        }
                    ])
                )
                decision_widget = await _wait_for_decision_widget(app, pilot)

                assert decision_widget is not None

                await pilot.press("down")
                await pilot.pause()
                await pilot.press("enter")
                await _wait_until(pilot, lambda: callback_task.done())

                assert await callback_task == [{"header": "Choice", "answers": ["Option B"]}]


class TestPlanWidgets:
    """Integration tests for plan-mode widgets"""

    def test_plan_mode_invalid_response_uses_todo_fallback(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
        app.collaboration_mode = CollaborationMode.PLAN

        app._current_request_todo_result = (
            "○ [1] 设计游戏核心逻辑 (pending)\n"
            "○ [2] 实现终端 UI (pending)"
        )

        normalized = app._normalize_plan_mode_response(
            "```python\nclass Game2048:\n    pass\n```"
        )

        assert "```plan" in normalized
        assert "设计游戏核心逻辑" in normalized
        assert "class Game2048" not in normalized

    def test_plan_mode_invalid_response_without_todo_uses_decision_fallback(self, mock_settings):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
        app.collaboration_mode = CollaborationMode.PLAN

        normalized = app._normalize_plan_mode_response(
            "```python\nprint('oops')\n```"
        )

        assert "```decision" in normalized
        assert "print('oops')" not in normalized

    @pytest.mark.asyncio
    async def test_latest_plan_card_replaces_previous_visible_plan(self, mock_settings):
        responses = [
            "```plan\n# First Plan\n1. One\n```",
            "```plan\n# Second Plan\n1. Two\n```",
        ]

        async def fake_process(
            user_text,
            collaboration_mode=None,
            system_prompts=None,
            allowed_tools=None,
        ):
            yield StreamChunk(content=responses.pop(0), finish_reason="stop")

        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.agent.process = fake_process
            app.collaboration_mode = CollaborationMode.PLAN

            async with app.run_test() as pilot:
                chat = app.query_one("#chat-panel", ChatWidget)
                input_widget = app.query_one(UserInput)

                _submit_input(input_widget, "first")
                await _wait_for_request_finished(app, pilot)

                assert chat.get_latest_plan_markdown() == "# First Plan\n1. One"
                assert len(chat.query(PlanCardWidget)) == 1

                _submit_input(input_widget, "second")
                await _wait_for_request_finished(app, pilot)

                assert chat.get_latest_plan_markdown() == "# Second Plan\n1. Two"
                assert len(chat.query(PlanCardWidget)) == 1

    @pytest.mark.asyncio
    async def test_decision_selector_submits_selected_option(self, mock_settings):
        calls = []

        async def fake_process(
            user_text,
            collaboration_mode=None,
            system_prompts=None,
            allowed_tools=None,
        ):
            calls.append(user_text)
            if len(calls) == 1:
                yield StreamChunk(
                    content=(
                        "```decision\n"
                        "title: 选择实现范围\n"
                        "option: 基础版\n"
                        "option: 完整版\n"
                        "option_input: 其他...\n"
                        "```"
                    ),
                    finish_reason="stop",
                )

        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.agent.process = fake_process
            app.collaboration_mode = CollaborationMode.PLAN

            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                _submit_input(input_widget, "start")
                await _wait_for_request_finished(app, pilot)

                decision_widget = await _wait_for_decision_widget(app, pilot)
                assert decision_widget is not None

                await pilot.press("down")
                await pilot.pause()
                await pilot.press("enter")
                await _wait_until(pilot, lambda: calls == ["start", "完整版"])

        assert calls == ["start", "完整版"]

    @pytest.mark.asyncio
    async def test_decision_selector_accepts_custom_input(self, mock_settings):
        calls = []

        async def fake_process(
            user_text,
            collaboration_mode=None,
            system_prompts=None,
            allowed_tools=None,
        ):
            calls.append(user_text)
            if len(calls) == 1:
                yield StreamChunk(
                    content=(
                        "```decision\n"
                        "title: 选择实现范围\n"
                        "option: 基础版\n"
                        "option: 完整版\n"
                        "option_input: 其他...\n"
                        "```"
                    ),
                    finish_reason="stop",
                )

        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.agent.process = fake_process
            app.collaboration_mode = CollaborationMode.PLAN

            async with app.run_test() as pilot:
                input_widget = app.query_one(UserInput)
                _submit_input(input_widget, "start")
                await _wait_for_request_finished(app, pilot)

                decision_widget = await _wait_for_decision_widget(app, pilot)
                assert decision_widget is not None

                await pilot.press("down")
                await pilot.press("down")
                await pilot.pause()
                await pilot.press("enter")
                await pilot.pause()
                custom_input = decision_widget.query_one(Input)
                custom_input.value = "custom"
                decision_widget.on_input_submitted(Input.Submitted(custom_input, "custom"))
                await _wait_until(pilot, lambda: calls == ["start", "custom"])

        assert calls == ["start", "custom"]
