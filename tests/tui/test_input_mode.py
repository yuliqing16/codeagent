"""Tests for input mode functionality"""

import pytest
from unittest.mock import MagicMock
from textual.app import App
from textual.widgets import Input, Static

from codeflow.collaboration import CollaborationMode
from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.commands.registry import CommandRegistry
from codeflow.tui.widgets.input import CommandCompleter, InputContainer, UserInput, InputMode


class MockCommand(BaseCommand):
    """Minimal command used by input widget tests."""

    name = "mock"
    description = "Mock command"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(success=True, message="ok")


class HelpCommand(BaseCommand):
    """Minimal help command used by input widget tests."""

    name = "help"
    description = "Show help"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(success=True, message="ok")


class TestInputMode:
    """Test input mode detection"""
    
    def test_default_mode_is_prompt(self):
        """Default mode should be PROMPT"""
        widget = UserInput()
        assert widget.current_mode == InputMode.PROMPT
    
    def test_slash_prefix_triggers_command_mode(self):
        """Text starting with / should be COMMAND mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("/help")
        assert mode == InputMode.COMMAND
    
    def test_exclamation_prefix_triggers_shell_mode(self):
        """Text starting with ! should be SHELL mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("!ls")
        assert mode == InputMode.SHELL
    
    def test_plain_text_is_prompt_mode(self):
        """Plain text should be PROMPT mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("hello world")
        assert mode == InputMode.PROMPT
    
    def test_empty_text_is_prompt_mode(self):
        """Empty text should be PROMPT mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("")
        assert mode == InputMode.PROMPT
    
    def test_get_prefix_for_prompt(self):
        """Prompt mode prefix should use terminal-style chevron"""
        widget = UserInput()
        widget.current_mode = InputMode.PROMPT
        assert widget.get_prefix() == ">"
    
    def test_get_prefix_for_command(self):
        """Command mode prefix should use slash"""
        widget = UserInput()
        widget.current_mode = InputMode.COMMAND
        assert widget.get_prefix() == "/"
    
    def test_get_prefix_for_shell(self):
        """Shell mode prefix should use bang"""
        widget = UserInput()
        widget.current_mode = InputMode.SHELL
        assert widget.get_prefix() == "!"
    
    def test_double_slash_is_command_mode(self):
        """Double slash should still be COMMAND mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("//comment")
        assert mode == InputMode.COMMAND
    
    def test_double_exclamation_is_shell_mode(self):
        """Double exclamation should still be SHELL mode"""
        widget = UserInput()
        mode = widget._get_mode_from_text("!!history")
        assert mode == InputMode.SHELL

    def test_arrow_keys_not_intercepted_in_prompt_mode(self):
        """Arrow keys should keep native input behavior outside command completion"""
        widget = UserInput()
        widget.current_mode = InputMode.PROMPT

        event = MagicMock()
        event.key = "up"

        handled = widget.on_key(event)

        assert handled is False
        event.prevent_default.assert_not_called()


class InputTestApp(App):
    """Simple test app for testing UserInput"""
    
    def compose(self):
        yield UserInput()


class TestInputModeAsync:
    """Async tests for input mode with app context"""
    
    @pytest.mark.asyncio
    async def test_esc_resets_mode_to_prompt(self):
        """ESC key should reset mode to PROMPT"""
        async with InputTestApp().run_test() as pilot:
            input_widget = pilot.app.query_one(UserInput)
            # Set mode to COMMAND
            input_widget.current_mode = InputMode.COMMAND
            # Simulate ESC key
            await pilot.press("escape")
            assert input_widget.current_mode == InputMode.PROMPT
    
    @pytest.mark.asyncio
    async def test_esc_clears_input_value(self):
        """ESC key should clear input value"""
        async with InputTestApp().run_test() as pilot:
            input_widget = pilot.app.query_one(UserInput)
            # Set some input value
            input_widget.value = "test input"
            # Simulate ESC key
            await pilot.press("escape")
            assert input_widget.value == ""

    @pytest.mark.asyncio
    async def test_slash_mode_keeps_prefix_out_of_visible_input(self):
        """Typing a slash command should not leave a duplicated slash in the input value"""
        async with InputTestApp().run_test() as pilot:
            input_widget = pilot.app.query_one(UserInput)

            await pilot.click(UserInput)
            await pilot.press("/", "h", "e", "l", "p")
            await pilot.pause(delay=0.1)

            assert input_widget.current_mode == InputMode.COMMAND
            assert input_widget.value == "help"

    @pytest.mark.asyncio
    async def test_shell_mode_keeps_prefix_out_of_visible_input(self):
        """Typing a shell command should not leave a duplicated bang in the input value"""
        async with InputTestApp().run_test() as pilot:
            input_widget = pilot.app.query_one(UserInput)

            await pilot.click(UserInput)
            await pilot.press("!", "l", "s")
            await pilot.pause(delay=0.1)

            assert input_widget.current_mode == InputMode.SHELL
            assert input_widget.value == "ls"

    @pytest.mark.asyncio
    async def test_prompt_history_recall_with_arrow_keys(self):
        """Submitted prompt messages should be recallable with up/down"""
        async with InputTestApp().run_test() as pilot:
            input_widget = pilot.app.query_one(UserInput)

            await pilot.click(UserInput)
            await pilot.press("f", "i", "r", "s", "t", "enter")
            await pilot.pause(delay=0.1)
            await pilot.press("s", "e", "c", "o", "n", "d", "enter")
            await pilot.pause(delay=0.1)

            await pilot.press("up")
            await pilot.pause(delay=0.1)
            assert input_widget.value == "second"

            await pilot.press("up")
            await pilot.pause(delay=0.1)
            assert input_widget.value == "first"

            await pilot.press("down")
            await pilot.pause(delay=0.1)
            assert input_widget.value == "second"

    @pytest.mark.asyncio
    async def test_down_restores_draft_after_history_navigation(self):
        """Navigating back to the newest history position should restore the draft"""
        async with InputTestApp().run_test() as pilot:
            input_widget = pilot.app.query_one(UserInput)

            await pilot.click(UserInput)
            await pilot.press("f", "i", "r", "s", "t", "enter")
            await pilot.pause(delay=0.1)
            await pilot.press("d", "r", "a", "f", "t")
            await pilot.pause(delay=0.1)

            await pilot.press("up")
            await pilot.pause(delay=0.1)
            assert input_widget.value == "first"

            await pilot.press("down")
            await pilot.pause(delay=0.1)
            assert input_widget.value == "draft"

    @pytest.mark.asyncio
    async def test_histories_are_kept_separate_per_mode(self):
        """Prompt, command, and shell modes should recall their own histories only"""
        async with InputTestApp().run_test() as pilot:
            input_widget = pilot.app.query_one(UserInput)

            await pilot.click(UserInput)
            await pilot.press("/", "h", "e", "l", "p", "enter")
            await pilot.pause(delay=0.1)
            await pilot.press("p", "r", "o", "m", "p", "t", "enter")
            await pilot.pause(delay=0.1)
            await pilot.press("!", "l", "s", "enter")
            await pilot.pause(delay=0.1)

            await pilot.press("up")
            await pilot.pause(delay=0.1)
            assert input_widget.current_mode == InputMode.PROMPT
            assert input_widget.value == "prompt"

            await pilot.press("escape")
            await pilot.pause(delay=0.1)
            await pilot.press("/")
            await pilot.pause(delay=0.1)
            await pilot.press("up")
            await pilot.pause(delay=0.1)
            assert input_widget.current_mode == InputMode.COMMAND
            assert input_widget.value == "help"

            await pilot.press("escape")
            await pilot.pause(delay=0.1)
            await pilot.press("!")
            await pilot.pause(delay=0.1)
            await pilot.press("up")
            await pilot.pause(delay=0.1)
            assert input_widget.current_mode == InputMode.SHELL
            assert input_widget.value == "ls"

    @pytest.mark.asyncio
    async def test_command_history_keeps_arrow_focus_after_first_recall(self):
        """Command history should keep using arrows even when the completer is visible"""
        registry = CommandRegistry()
        registry.register(MockCommand())
        registry.register(HelpCommand())

        class TestApp(App):
            def compose(self):
                yield InputContainer(registry)

        async with TestApp().run_test() as pilot:
            input_widget = pilot.app.query_one(UserInput)
            completer = pilot.app.query_one("#command-completer", CommandCompleter)
            input_widget._history[InputMode.COMMAND] = ["help", "mock"]

            await pilot.click(UserInput)
            await pilot.press("/")
            completer.show("")
            await pilot.press("up")
            await pilot.pause(delay=0.1)
            assert input_widget.value == "mock"

            await pilot.press("up")
            await pilot.pause(delay=0.1)
            assert input_widget.value == "help"

            await pilot.press("down")
            await pilot.pause(delay=0.1)
            assert input_widget.value == "mock"


@pytest.mark.asyncio
async def test_input_container_has_status_bar():
    """Test that InputContainer includes StatusBarWidget"""
    from textual.app import App
    from codeflow.commands.registry import CommandRegistry
    from codeflow.tui.widgets.input import InputContainer
    from codeflow.tui.widgets.status_bar import StatusBarWidget
    
    registry = CommandRegistry()
    
    class TestApp(App):
        def compose(self):
            yield InputContainer(registry)
    
    async with TestApp().run_test() as pilot:
        container = pilot.app.query_one(InputContainer)
        # Check that StatusBarWidget exists
        status_bar = container.query_one("#status-bar", StatusBarWidget)
        assert status_bar is not None


@pytest.mark.asyncio
async def test_input_container_get_status_bar():
    """Test that InputContainer provides get_status_bar method"""
    from codeflow.commands.registry import CommandRegistry
    from codeflow.tui.widgets.input import InputContainer
    from codeflow.tui.widgets.status_bar import StatusBarWidget
    
    registry = CommandRegistry()
    
    class TestApp(App):
        def compose(self):
            yield InputContainer(registry)
    
    async with TestApp().run_test() as pilot:
        container = pilot.app.query_one(InputContainer)
        status_bar = container.get_status_bar()
        assert isinstance(status_bar, StatusBarWidget)


@pytest.mark.asyncio
async def test_input_container_mode_hint_tracks_collaboration_and_input_modes():
    from codeflow.commands.registry import CommandRegistry
    from codeflow.tui.widgets.input import InputContainer

    registry = CommandRegistry()

    class TestApp(App):
        def compose(self):
            yield InputContainer(registry)

    async with TestApp().run_test() as pilot:
        container = pilot.app.query_one(InputContainer)
        input_widget = container.query_one(UserInput)

        container.set_collaboration_mode(CollaborationMode.PLAN)
        input_widget.current_mode = InputMode.SHELL
        await pilot.pause(delay=0.1)

        hint_text = container.get_mode_hint_text()

        assert "Plan" in hint_text
        assert "Shell" in hint_text
        assert "Shift+Tab" in hint_text


@pytest.mark.asyncio
async def test_input_container_prefix_updates_with_mode():
    """Prefix indicator should reflect current input mode"""
    from codeflow.commands.registry import CommandRegistry
    from codeflow.tui.widgets.input import InputContainer

    registry = CommandRegistry()

    class TestApp(App):
        def compose(self):
            yield InputContainer(registry)

    async with TestApp().run_test() as pilot:
        container = pilot.app.query_one(InputContainer)
        input_widget = container.query_one(UserInput)
        prefix = container.query_one(".input-prefix", Static)

        await pilot.click(UserInput)
        await pilot.press("/")
        await pilot.pause(delay=0.1)

        assert "/" in str(prefix.render())


@pytest.mark.asyncio
async def test_apply_completion_uses_compact_command_text():
    """Command completion should fill the command text without an extra slash"""
    async with InputTestApp().run_test() as pilot:
        widget = pilot.app.query_one(UserInput)
        widget.current_mode = InputMode.COMMAND

        widget.apply_completion("help")
        await pilot.pause()

        assert widget.value == "help "


@pytest.mark.asyncio
async def test_input_container_has_tray_class():
    """Input container should expose tray styling class"""
    from codeflow.commands.registry import CommandRegistry
    from codeflow.tui.widgets.input import InputContainer

    registry = CommandRegistry()

    class TestApp(App):
        def compose(self):
            yield InputContainer(registry)

    async with TestApp().run_test() as pilot:
        container = pilot.app.query_one(InputContainer)
        assert container.has_class("input-tray")
