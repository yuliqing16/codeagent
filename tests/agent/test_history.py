import pytest
import tempfile
import os
from pathlib import Path
from codeflow.agent.history import SessionManager, Session, SessionMessage
from codeflow.agent.context import ContextManager, ToolCall


def test_create_session():
    manager = SessionManager()
    session = manager.create_session(model="test-model")
    
    assert session.id != ""
    assert session.model == "test-model"
    assert len(session.messages) == 0


def test_add_message():
    manager = SessionManager()
    manager.create_session()
    manager.add_message("user", "Hello")
    manager.add_message("assistant", "Hi there!")
    
    session = manager.get_current_session()
    assert len(session.messages) == 2
    assert session.messages[0].role == "user"
    assert session.messages[1].content == "Hi there!"
    assert session.messages[0].kind == "chat"


def test_save_and_load_session():
    with tempfile.TemporaryDirectory() as tmpdir:
        # Override history dir
        manager = SessionManager()
        manager.history_dir = Path(tmpdir)
        
        session = manager.create_session(model="test")
        manager.add_message("user", "Test message")
        manager.save_session()
        
        # Load it back
        loaded = manager.load_session(session.id)
        
        assert loaded is not None
        assert loaded.model == "test"
        assert len(loaded.messages) == 1
        assert loaded.messages[0].content == "Test message"


def test_list_sessions():
    with tempfile.TemporaryDirectory() as tmpdir:
        manager = SessionManager()
        manager.history_dir = Path(tmpdir)
        
        # Create multiple sessions
        for i in range(3):
            manager.create_session(model=f"model-{i}")
            manager.add_message("user", f"Message {i}")
            manager.save_session()
        
        sessions = manager.list_sessions()
        assert len(sessions) == 3


def test_delete_session():
    with tempfile.TemporaryDirectory() as tmpdir:
        manager = SessionManager()
        manager.history_dir = Path(tmpdir)
        
        session = manager.create_session()
        manager.save_session()
        
        assert manager.delete_session(session.id) is True
        assert manager.load_session(session.id) is None


def test_auto_title_generation():
    with tempfile.TemporaryDirectory() as tmpdir:
        manager = SessionManager()
        manager.history_dir = Path(tmpdir)
        
        session = manager.create_session()
        manager.add_message("user", "This is a very long message that should be truncated in the title")
        manager.save_session()
        
        loaded = manager.load_session(session.id)
        assert loaded.title.startswith("This is a very long message")
        assert loaded.title.endswith("...")
        assert len(loaded.title) <= 53  # 50 chars + "..."


def test_add_file():
    manager = SessionManager()
    manager.create_session()
    manager.add_file("/path/to/file.py", "print('hello')")
    
    session = manager.get_current_session()
    assert len(session.files) == 1
    assert session.files[0].path == "/path/to/file.py"


def test_restore_to_context():
    manager = SessionManager()
    manager.create_session()
    manager.add_message("user", "Hello")
    manager.add_message("assistant", "Hi!")
    manager.add_file("/test.py", "code")
    
    # Mock context manager
    class MockContext:
        def __init__(self):
            self.messages = []
            self.files = []
        
        def add_message(self, role, content):
            self.messages.append((role, content))
        
        def add_file(self, path, content, last_modified):
            self.files.append((path, content, last_modified))
    
    context = MockContext()
    count = manager.restore_to_context(context)
    
    assert count == 2  # 2 messages
    assert len(context.messages) == 2
    assert len(context.files) == 1


def test_save_and_load_session_preserves_tool_metadata():
    with tempfile.TemporaryDirectory() as tmpdir:
        manager = SessionManager()
        manager.history_dir = Path(tmpdir)

        manager.create_session(model="test")
        manager.add_message(
            "assistant",
            "Calling tool",
            tool_calls=[ToolCall(id="call-1", name="Read", arguments='{"file_path":"/tmp/a.py"}')],
        )
        manager.add_message("tool", "tool result", tool_call_id="call-1")
        manager.save_session()

        loaded = manager.load_session(manager.get_current_session().id)

        assert loaded is not None
        assert loaded.messages[0].tool_calls is not None
        assert loaded.messages[0].tool_calls[0]["id"] == "call-1"
        assert loaded.messages[1].tool_call_id == "call-1"


def test_restore_to_context_preserves_tool_metadata_and_summary():
    manager = SessionManager()
    manager.create_session(model="test")
    manager.add_message(
        "assistant",
        "Calling tool",
        tool_calls=[ToolCall(id="call-1", name="Read", arguments='{"file_path":"/tmp/a.py"}')],
    )
    manager.add_message("tool", "tool result", tool_call_id="call-1")
    manager.set_summary("summary text", "detailed summary")

    context = ContextManager()
    count = manager.restore_to_context(context)

    assert count == 2
    assert context.conversation_layer.messages[0].tool_calls is not None
    assert context.conversation_layer.messages[0].tool_calls[0].id == "call-1"
    assert context.conversation_layer.messages[1].tool_call_id == "call-1"
    assert context.conversation_layer.summary == "summary text"
    assert context.conversation_layer.detailed_summary == "detailed summary"


def test_restore_to_context_preserves_file_last_modified():
    manager = SessionManager()
    manager.create_session(model="test")
    manager.add_file("/test.py", "code", last_modified=123.45)

    context = ContextManager()
    manager.restore_to_context(context)

    restored = context.project_layer.get_file("/test.py")
    assert restored is not None
    assert restored.last_modified == 123.45


def test_restore_to_context_legacy_context_still_works():
    manager = SessionManager()
    manager.create_session(model="test")
    manager.add_message("user", "Hello")

    class LegacyContext:
        def __init__(self):
            self.messages = []
            self.files = []

        def add_message(self, role, content):
            self.messages.append((role, content))

        def add_file(self, path, content, last_modified):
            self.files.append((path, content, last_modified))

    context = LegacyContext()
    count = manager.restore_to_context(context)

    assert count == 1
    assert context.messages == [("user", "Hello")]


def test_restore_to_context_does_not_swallow_internal_type_error():
    manager = SessionManager()
    manager.create_session(model="test")
    manager.add_message("user", "Hello")

    class BrokenContext:
        def add_message(self, role, content, tool_calls=None, tool_call_id=None):
            raise TypeError("internal bug")

        def add_file(self, path, content, last_modified):
            return None

    with pytest.raises(TypeError, match="internal bug"):
        manager.restore_to_context(BrokenContext())


def test_shell_events_are_persisted_with_shell_kind():
    manager = SessionManager()
    manager.create_session(model="test")
    manager.add_message("user", "!echo hello", kind="shell")
    manager.add_message("system", "$ echo hello\nhello", kind="shell")

    session = manager.get_current_session()

    assert session.messages[0].kind == "shell"
    assert session.messages[1].kind == "shell"


def test_restore_to_context_skips_shell_events():
    manager = SessionManager()
    manager.create_session(model="test")
    manager.add_message("user", "Hello")
    manager.add_message("user", "!pwd", kind="shell")
    manager.add_message("system", "$ pwd\n/tmp", kind="shell")
    manager.add_message("assistant", "Hi")

    context = ContextManager()
    count = manager.restore_to_context(context)

    assert count == 2
    assert [message.content for message in context.conversation_layer.messages] == ["Hello", "Hi"]
