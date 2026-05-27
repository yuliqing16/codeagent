"""Tests for persistent input history management."""

import json
from pathlib import Path

import pytest

from codeflow.input_history import (
    InputHistoryStore,
    MAX_HISTORY_ENTRIES,
    load_history,
    save_history,
    _history_path,
)


# -- Low-level helper tests --------------------------------------------------

class TestLoadSaveHistory:
    """Tests for the standalone load/save helpers."""

    def test_load_returns_empty_for_missing_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        assert load_history("prompt") == []

    def test_save_and_load_roundtrip(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        entries = ["hello", "world", "foo bar"]
        save_history("prompt", entries)
        assert load_history("prompt") == entries

    def test_load_handles_corrupt_json(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        path = _history_path("prompt")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not valid json{{{", encoding="utf-8")
        assert load_history("prompt") == []

    def test_load_filters_empty_strings(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        path = _history_path("prompt")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(["hello", "", "  ", "world"]), encoding="utf-8")
        result = load_history("prompt")
        assert result == ["hello", "world"]

    def test_save_trims_to_max_entries(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        # Create a list that exceeds the cap
        entries = [f"entry-{i}" for i in range(MAX_HISTORY_ENTRIES + 500)]
        save_history("prompt", entries)
        loaded = load_history("prompt")
        assert len(loaded) == MAX_HISTORY_ENTRIES
        # The newest entries should be kept
        assert loaded[0] == f"entry-{500}"
        assert loaded[-1] == f"entry-{MAX_HISTORY_ENTRIES + 499}"

    def test_separate_modes_are_stored_independently(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        save_history("prompt", ["prompt-entry"])
        save_history("command", ["/help", "/models"])
        save_history("shell", ["ls -la"])

        assert load_history("prompt") == ["prompt-entry"]
        assert load_history("command") == ["/help", "/models"]
        assert load_history("shell") == ["ls -la"]

    def test_save_creates_directory(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        # Directory doesn't exist yet
        save_history("prompt", ["test"])
        assert _history_path("prompt").exists()


# -- InputHistoryStore tests -------------------------------------------------

class TestInputHistoryStore:
    """Tests for the InputHistoryStore class."""

    def test_record_and_get(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        store = InputHistoryStore()
        store.load_all()

        store.record("prompt", "hello")
        store.record("prompt", "world")

        assert store.get("prompt") == ["hello", "world"]

    def test_record_ignores_empty(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        store = InputHistoryStore()
        store.load_all()

        store.record("prompt", "")
        store.record("prompt", "   ")

        assert store.get("prompt") == []

    def test_record_deduplicates_consecutive(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        store = InputHistoryStore()
        store.load_all()

        store.record("prompt", "hello")
        store.record("prompt", "hello")  # Duplicate consecutive
        store.record("prompt", "world")
        store.record("prompt", "hello")  # Not consecutive, should be kept

        assert store.get("prompt") == ["hello", "world", "hello"]

    def test_flush_writes_dirty_modes(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        store = InputHistoryStore()
        store.load_all()

        store.record("prompt", "hello")
        store.record("shell", "ls")
        store.flush()

        # Load fresh from disk
        store2 = InputHistoryStore()
        store2.load_all()
        assert store2.get("prompt") == ["hello"]
        assert store2.get("shell") == ["ls"]

    def test_flush_all_writes_everything(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        store = InputHistoryStore()
        store.load_all()

        store.record("prompt", "hello")
        store.flush_all()

        store2 = InputHistoryStore()
        store2.load_all()
        assert store2.get("prompt") == ["hello"]

    def test_get_returns_copy(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        store = InputHistoryStore()
        store.load_all()

        store.record("prompt", "hello")
        entries = store.get("prompt")
        entries.append("mutated")
        # Original should be unchanged
        assert store.get("prompt") == ["hello"]

    def test_load_all_populates_from_disk(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        # Pre-populate on disk
        save_history("prompt", ["existing"])
        save_history("command", ["/help"])

        store = InputHistoryStore()
        store.load_all()

        assert store.get("prompt") == ["existing"]
        assert store.get("command") == ["/help"]
        assert store.get("shell") == []

    def test_get_store_singleton(self, tmp_path, monkeypatch):
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        # Reset the global singleton
        import codeflow.input_history as mod
        mod._global_store = None

        store1 = InputHistoryStore.get_store()
        store2 = InputHistoryStore.get_store()
        assert store1 is store2

        # Clean up
        mod._global_store = None


# -- Integration: UserInput with history store --------------------------------

class TestUserInputWithHistory:
    """Tests that UserInput correctly uses InputHistoryStore."""

    def test_user_input_accepts_history_store(self, tmp_path, monkeypatch):
        """UserInput should accept an optional history_store parameter."""
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        from codeflow.tui.widgets.input import UserInput, InputMode

        store = InputHistoryStore()
        store.load_all()
        store.record("prompt", "previous entry")

        widget = UserInput(history_store=store)
        # The widget should have loaded the existing history
        assert widget._history[InputMode.PROMPT] == ["previous entry"]

    def test_user_input_without_history_store(self):
        """UserInput should still work without a history_store."""
        from codeflow.tui.widgets.input import UserInput, InputMode

        widget = UserInput()
        assert widget._history == {mode: [] for mode in InputMode}

    def test_record_entry_persists_to_store(self, tmp_path, monkeypatch):
        """Recording an entry should persist it via the store."""
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        from codeflow.tui.widgets.input import UserInput, InputMode

        store = InputHistoryStore()
        store.load_all()

        widget = UserInput(history_store=store)
        widget.current_mode = InputMode.PROMPT
        widget._record_history_entry("hello world")

        # In-memory
        assert widget._history[InputMode.PROMPT] == ["hello world"]
        # Store
        assert store.get("prompt") == ["hello world"]

    def test_record_entry_deduplicates_consecutive(self, tmp_path, monkeypatch):
        """Recording the same entry twice should not create a duplicate."""
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        from codeflow.tui.widgets.input import UserInput, InputMode

        store = InputHistoryStore()
        store.load_all()

        widget = UserInput(history_store=store)
        widget.current_mode = InputMode.PROMPT
        widget._record_history_entry("hello")
        widget._record_history_entry("hello")

        assert widget._history[InputMode.PROMPT] == ["hello"]

    def test_history_survives_across_sessions(self, tmp_path, monkeypatch):
        """History recorded in one session should be available in the next."""
        monkeypatch.setattr("codeflow.input_history.get_input_history_dir", lambda: tmp_path)
        from codeflow.tui.widgets.input import UserInput, InputMode

        # Session 1
        store1 = InputHistoryStore()
        store1.load_all()
        widget1 = UserInput(history_store=store1)
        widget1.current_mode = InputMode.PROMPT
        widget1._record_history_entry("session one message")
        widget1._record_history_entry("another message")
        store1.flush()

        # Session 2 - new store instance loads from disk
        store2 = InputHistoryStore()
        store2.load_all()
        widget2 = UserInput(history_store=store2)

        assert widget2._history[InputMode.PROMPT] == ["session one message", "another message"]
