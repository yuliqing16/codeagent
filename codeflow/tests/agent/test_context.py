import pytest
from codeflow.agent.context import ContextManager, Message


def test_add_message():
    ctx = ContextManager()
    ctx.add_message("user", "Hello")
    ctx.add_message("assistant", "Hi there!")
    
    assert len(ctx.messages) == 2
    assert ctx.messages[0].role == "user"
    assert ctx.messages[1].role == "assistant"


def test_build_messages():
    ctx = ContextManager()
    ctx.add_message("user", "Hello")
    
    messages = ctx.build_messages()
    assert len(messages) == 2  # system + user
    assert messages[0]["role"] == "system"


def test_add_file():
    ctx = ContextManager()
    ctx.add_file("/path/to/file.py", "print('hello')")
    
    assert "/path/to/file.py" in ctx.files
    assert ctx.files["/path/to/file.py"].content == "print('hello')"


def test_token_counting():
    ctx = ContextManager()
    ctx.add_message("user", "Hello world")
    
    count = ctx.count_tokens()
    assert count > 0
