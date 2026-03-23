"""Tests for input mode functionality"""

import pytest
from codeflow.tui.widgets.input import UserInput, InputMode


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
        """Prompt mode prefix should be '> '"""
        widget = UserInput()
        widget.current_mode = InputMode.PROMPT
        assert widget.get_prefix() == "> "
    
    def test_get_prefix_for_command(self):
        """Command mode prefix should be '/ '"""
        widget = UserInput()
        widget.current_mode = InputMode.COMMAND
        assert widget.get_prefix() == "/ "
    
    def test_get_prefix_for_shell(self):
        """Shell mode prefix should be '! '"""
        widget = UserInput()
        widget.current_mode = InputMode.SHELL
        assert widget.get_prefix() == "! "
