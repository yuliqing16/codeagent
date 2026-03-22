import pytest
import tempfile
import os
from pathlib import Path
from codeflow.agent.history import SessionManager, Session, SessionMessage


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
