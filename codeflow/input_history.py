"""Persistent input history management for CodeFlow.

Stores per-mode input histories (prompt, command, shell) as JSON files under
``~/.codeflow/history/`` so that they survive across sessions.  Each mode
keeps its own file, and the total number of entries is capped at
:pydata:`MAX_HISTORY_ENTRIES` (default 10 000).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Optional

from codeflow.config.paths import get_input_history_dir

MAX_HISTORY_ENTRIES = 10_000


def _history_dir() -> Path:
    """Return ``~/.codeflow/history/``, creating it if necessary."""
    d = get_input_history_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _history_path(mode: str) -> Path:
    """Return the JSON file path for *mode*."""
    return _history_dir() / f"input_{mode}.json"


def load_history(mode: str) -> list[str]:
    """Load the persisted history list for *mode*.

    Returns an empty list when the file does not exist or is invalid.
    """
    path = _history_path(mode)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            # Ensure all entries are strings
            return [str(entry) for entry in data if str(entry).strip()]
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        pass
    return []


def save_history(mode: str, entries: list[str]) -> None:
    """Persist *entries* for *mode*, trimming to :pydata:`MAX_HISTORY_ENTRIES`."""
    # Trim from the front (oldest entries) to keep the cap.
    trimmed = entries[-MAX_HISTORY_ENTRIES:] if len(entries) > MAX_HISTORY_ENTRIES else entries
    path = _history_path(mode)
    try:
        path.write_text(json.dumps(trimmed, ensure_ascii=False, indent=None) + "\n", encoding="utf-8")
    except OSError:
        # Silently fail – history persistence is best-effort.
        pass


class InputHistoryStore:
    """Thread-safe, in-memory history store backed by persistent JSON files.

    The store keeps three independent lists keyed by mode name
    (``"prompt"``, ``"command"``, ``"shell"``).  Callers should use
    :class:`codeflow.tui.widgets.input.InputMode` values, but the store
    itself only cares about the string name.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._histories: dict[str, list[str]] = {}
        self._dirty: set[str] = set()

    # -- public API ----------------------------------------------------------

    def load_all(self) -> None:
        """Load all mode histories from disk."""
        for mode in ("prompt", "command", "shell"):
            self._histories[mode] = load_history(mode)

    def get(self, mode: str) -> list[str]:
        """Return the history list for *mode* (may be empty)."""
        with self._lock:
            return list(self._histories.get(mode, []))

    def record(self, mode: str, text: str) -> None:
        """Append *text* to the history for *mode* and mark it for saving.

        Duplicate consecutive entries are collapsed: if the last entry is
        identical to *text*, the new entry is silently dropped.
        """
        text = text.strip()
        if not text:
            return
        with self._lock:
            entries = self._histories.setdefault(mode, [])
            # Avoid duplicate consecutive entries
            if entries and entries[-1] == text:
                return
            entries.append(text)
            # Cap in memory
            if len(entries) > MAX_HISTORY_ENTRIES:
                self._histories[mode] = entries[-MAX_HISTORY_ENTRIES:]
            self._dirty.add(mode)

    def flush(self) -> None:
        """Write all dirty histories to disk."""
        with self._lock:
            dirty = set(self._dirty)
            self._dirty.clear()
        for mode in dirty:
            entries = self._histories.get(mode, [])
            save_history(mode, entries)

    def flush_all(self) -> None:
        """Write *all* histories to disk regardless of dirty state."""
        with self._lock:
            modes = list(self._histories.keys())
        for mode in modes:
            entries = self._histories.get(mode, [])
            save_history(mode, entries)

    # -- convenience ---------------------------------------------------------

    @staticmethod
    def get_store() -> "InputHistoryStore":
        """Return the global :class:`InputHistoryStore` singleton.

        Lazily creates and loads it on first access.
        """
        global _global_store
        if _global_store is None:
            _global_store = InputHistoryStore()
            _global_store.load_all()
        return _global_store


# Module-level singleton
_global_store: Optional[InputHistoryStore] = None
