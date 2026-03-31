# Stream REPL Preview Web Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix streaming semantics, REPL settings persistence, preview sidebar stability, and default web-tool availability without redesigning the surrounding architecture.

**Architecture:** Keep the current module boundaries and make the smallest behavior-correct changes. Follow TDD for each affected area: write a failing test, run it, implement the minimum fix, then re-run targeted and full verification.

**Tech Stack:** Python 3.11, pytest, pytest-asyncio, Textual, httpx, aiohttp, html2text

---

### Task 1: Fix Real Streaming Semantics

**Files:**
- Modify: `codeflow/model/client.py`
- Test: `tests/model/test_client.py`

**Step 1: Write the failing test**

- Add a test proving retry still happens before the first emitted chunk.
- Add a test proving a mid-stream failure after one emitted chunk does not retry and instead raises the original error.

**Step 2: Run test to verify it fails**

Run: `pytest tests/model/test_client.py -v`

**Step 3: Write minimal implementation**

- Emit chunks immediately from `_stream_internal()`.
- Track whether any chunk has already been yielded.
- Only retry when the stream has not emitted anything yet.

**Step 4: Run test to verify it passes**

Run: `pytest tests/model/test_client.py -v`

---

### Task 2: Persist REPL Settings Like TUI

**Files:**
- Modify: `codeflow/repl.py`
- Test: `tests/test_repl.py`

**Step 1: Write the failing test**

- Add a test proving `/model new-model` writes settings.
- Add a test proving the final `/auth` completion writes settings once.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_repl.py -v`

**Step 3: Write minimal implementation**

- Import `save_settings`.
- Save after successful non-pending `/model`.
- Save after the final successful `/auth` step.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_repl.py -v`

---

### Task 3: Stabilize Preview Rendering And Fix Snapshot

**Files:**
- Modify: `codeflow/tui/widgets/preview.py`
- Test: `tests/tui/test_preview.py`
- Test: `tests/tui/test_snapshots.py`

**Step 1: Write the failing test**

- Add a widget test for `show_file()` proving the preview body updates in place.
- Run the preview snapshot test to capture the current regression.

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_preview.py tests/tui/test_snapshots.py::test_preview_sidebar_with_file -v`

**Step 3: Write minimal implementation**

- Replace full child teardown with stable mounted widgets updated through `update()`.
- Keep the same visible content and metadata.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_preview.py tests/tui/test_snapshots.py::test_preview_sidebar_with_file -v`

---

### Task 4: Make WebFetch Available By Default

**Files:**
- Modify: `pyproject.toml`

**Step 1: Write the failing test**

- Use the existing packaging metadata as the test surface by asserting the dependencies list contains `aiohttp` and `html2text`.

**Step 2: Run test to verify it fails**

Run: `pytest tests/config/test_settings.py -v`

**Step 3: Write minimal implementation**

- Add `aiohttp` and `html2text` to `[project].dependencies`.

**Step 4: Run test to verify it passes**

Run: `pytest tests/config/test_settings.py -v`

---

### Task 5: Final Verification

**Files:**
- Verify only

**Step 1: Run focused verification**

Run: `pytest tests/model/test_client.py tests/test_repl.py tests/tui/test_preview.py tests/tui/test_snapshots.py::test_preview_sidebar_with_file tests/config/test_settings.py -v`

**Step 2: Run full verification**

Run: `pytest tests/ -v`
