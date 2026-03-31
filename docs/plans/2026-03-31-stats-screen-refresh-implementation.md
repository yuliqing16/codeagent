# Stats Screen Refresh Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make `/stats` use a shared stats provider and make `StatsScreen` refresh reliably update all displayed state.

**Architecture:** Extract stats collection into a shared provider module and let both `StatsCommand` and `StatsScreen` consume that schema. Keep UI changes minimal and focused on refresh correctness, repeated updates, and stable widget state.

**Tech Stack:** Python 3.11, pytest, Textual

---

### Task 1: Extract Shared Stats Provider

**Files:**
- Create: `codeflow/stats_context.py`
- Modify: `codeflow/commands/builtin.py`
- Test: `tests/commands/test_stats_command.py`

**Step 1: Write the failing test**

- Add a test asserting stats data collection can be called independently of `StatsCommand`.
- Add a test asserting `StatsCommand` uses the shared provider for both TUI and REPL paths.

**Step 2: Run test to verify it fails**

Run: `pytest tests/commands/test_stats_command.py -v`

**Step 3: Write minimal implementation**

- Move stats-data assembly into `codeflow/stats_context.py`.
- Update `StatsCommand` to call the provider.

**Step 4: Run test to verify it passes**

Run: `pytest tests/commands/test_stats_command.py -v`

---

### Task 2: Make StatsScreen Refresh Fully Rebuild UI State

**Files:**
- Modify: `codeflow/tui/screens/stats.py`
- Test: `tests/tui/test_stats_screen.py`

**Step 1: Write the failing test**

- Add a test asserting `update_stats()` updates basic stats text.
- Add a test asserting repeated refresh does not duplicate table columns.
- Add a test asserting progress bar warning/error classes reflect the newest stats state.

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_stats_screen.py -v`

**Step 3: Write minimal implementation**

- Add explicit widget reset logic for tables and progress bar classes.
- Ensure refresh/update rebuild all visual sections from the new data.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_stats_screen.py -v`

---

### Task 3: Support Sync Or Async Refresh Callback And Verify End-To-End

**Files:**
- Modify: `codeflow/tui/screens/stats.py`
- Modify: `tests/tui/test_app_integration.py`
- Test: `tests/tui/test_stats_screen.py`

**Step 1: Write the failing test**

- Add a test asserting `action_refresh()` supports async refresh callbacks.
- Add an integration test asserting `/stats` refresh can update the open screen without stale content.

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_stats_screen.py tests/tui/test_app_integration.py -v`

**Step 3: Write minimal implementation**

- Make refresh action await async callbacks when needed.
- Keep notifications and screen behavior stable.

**Step 4: Run focused tests and full verification**

Run: `pytest tests/commands/test_stats_command.py tests/tui/test_stats_screen.py tests/tui/test_app_integration.py -v`
Run: `pytest tests/ -v`
