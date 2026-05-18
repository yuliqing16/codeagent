# Input History Navigation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add up/down input history navigation to the TUI input field with separate histories for prompt, slash-command, and shell modes.

**Architecture:** Keep history state local to `UserInput`, because the behavior belongs to the input widget and already depends on local mode and completion state. Command completion remains higher priority than history navigation when the command picker is active, and restored history values stay in compact visible form without duplicated `/` or `!` prefixes.

**Tech Stack:** Python 3.11, Textual, pytest, pytest-asyncio

---

### Task 1: Document the feature behavior

**Files:**
- Create: `docs/plans/2026-03-28-input-history-navigation-design.md`
- Modify: `README.md`
- Modify: `AGENTS.md`

**Step 1: Write the documentation update**

Document that the input tray now supports per-mode history navigation with the up/down keys.

**Step 2: Verify documentation paths and wording**

Run: `sed -n '1,220p' README.md`
Expected: updated TUI usage section reflects history navigation.

### Task 2: Write the failing widget-level tests

**Files:**
- Modify: `tests/tui/test_input_mode.py`

**Step 1: Write the failing test**

Add tests that assert:
- submitted prompt input is stored and can be restored with `up`
- `down` restores the draft after navigating history
- prompt history does not leak into command or shell mode

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_input_mode.py -v`
Expected: FAIL because `UserInput` has no history state or navigation logic.

**Step 3: Write minimal implementation**

Update `codeflow/tui/widgets/input.py` with per-mode history storage and navigation helpers.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_input_mode.py -v`
Expected: PASS

### Task 3: Write the failing app integration tests

**Files:**
- Modify: `tests/tui/test_app_integration.py`

**Step 1: Write the failing test**

Add tests that assert:
- submitted prompt messages can be recalled with arrow keys in the running app
- command and shell histories are independent
- command completion still owns arrow keys while the completer is visible

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_app_integration.py -v`
Expected: FAIL because the app does not yet preserve or navigate input history.

**Step 3: Write minimal implementation**

Wire the new `UserInput` history behavior so it works through the pilot in the mounted app.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_app_integration.py -v`
Expected: PASS

### Task 4: Full verification

**Files:**
- Modify: `codeflow/tui/widgets/input.py`

**Step 1: Run targeted tests**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_app_integration.py -v`
Expected: PASS

**Step 2: Run full test suite**

Run: `pytest tests/ -v`
Expected: PASS

**Step 3: Verify app startup**

Run: `python3 -m codeflow`
Expected: app starts without import or input binding errors
