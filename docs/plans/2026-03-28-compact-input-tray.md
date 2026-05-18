# Compact Input Tray Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make the bottom input tray visually compact, switch mode prefixes to `>`, `/`, `!`, and restyle the inline activity indicator so it matches the context status row.

**Architecture:** Keep the existing `InputContainer` and `StatusBarWidget` structure, but shrink the tray CSS and move command/shell mode semantics from raw leading characters into explicit mode state. This preserves current command handling while removing duplicated visible prefixes and the bordered activity pill.

**Tech Stack:** Python, Textual, pytest, pytest-asyncio, pytest-textual-snapshot

---

### Task 1: Lock the new prefix behavior with tests

**Files:**
- Modify: `tests/tui/test_input_mode.py`
- Modify: `tests/tui/test_app_integration.py`

**Step 1: Write the failing test**

Add tests that assert:
- `UserInput.get_prefix()` returns `>`, `/`, `!`
- typing `/help` through the pilot leaves the input value as `help`
- typing `!ls` through the pilot leaves the input value as `ls`
- applying a command completion writes `help ` instead of `/help `

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_app_integration.py -v`

Expected: FAIL on old `Ask/Cmd/Sh` prefixes and old slash-preserving behavior.

**Step 3: Write minimal implementation**

Update `codeflow/tui/widgets/input.py` so mode prefixes are symbol-based and command/shell mode strips the leading mode character from visible input text while preserving submission semantics.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_app_integration.py -v`

Expected: PASS

### Task 2: Lock the compact status-row style with tests

**Files:**
- Modify: `tests/tui/test_status_bar.py`

**Step 1: Write the failing test**

Add tests that assert the activity display CSS no longer contains `border: round` or a dedicated background block, while still rendering operation text and elapsed time.

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_status_bar.py -v`

Expected: FAIL because the activity display still has bordered pill styling.

**Step 3: Write minimal implementation**

Update `codeflow/tui/widgets/status_bar.py` to remove bordered pill styling from `ProgressDisplay` and tighten status bar padding.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_status_bar.py -v`

Expected: PASS

### Task 3: Tighten the tray CSS and keep footer visible

**Files:**
- Modify: `codeflow/tui/widgets/input.py`
- Modify: `tests/tui/test_app_integration.py`

**Step 1: Write the failing test**

Add assertions for the compact tray CSS, such as reduced `.input-row` padding and a narrow `.input-prefix` without round border styling.

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_app_integration.py -v`

Expected: FAIL because the tray still uses padded row and boxed prefix styling.

**Step 3: Write minimal implementation**

Tighten the `InputContainer` CSS and keep the `Footer` mounted with a lower-contrast presentation.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_app_integration.py -v`

Expected: PASS

### Task 4: Update visual regression coverage

**Files:**
- Modify: `tests/tui/test_snapshots.py`
- Update: `tests/tui/__snapshots__/test_snapshots/*.raw`

**Step 1: Write the failing test**

Adjust snapshot setup helpers so command completion and status-bar scenarios reflect the new prefix/input behavior.

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_snapshots.py -v`

Expected: FAIL due to snapshot diffs.

**Step 3: Write minimal implementation**

Refresh the snapshot baselines after confirming the new layout matches the design.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_snapshots.py -v --snapshot-update`

Expected: PASS with updated baselines

### Task 5: Full verification

**Files:**
- Modify: `README.md` only if visual behavior documentation changed materially

**Step 1: Run targeted tests**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_status_bar.py tests/tui/test_app_integration.py tests/tui/test_snapshots.py -v`

Expected: PASS

**Step 2: Run full test suite**

Run: `pytest tests/ -v`

Expected: PASS

**Step 3: Verify app startup**

Run: `python3 -m codeflow`

Expected: app starts without import or layout errors
