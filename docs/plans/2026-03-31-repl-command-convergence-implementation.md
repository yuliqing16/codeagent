# REPL Command Convergence Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Converge REPL slash commands onto the shared command system while preserving REPL-native interaction and text output.

**Architecture:** Reuse the existing `CommandRegistry` and built-in command objects via a lightweight REPL adapter and a pending-command continuation state. Keep REPL-only commands local and provide textual fallbacks for commands that currently assume TUI screens.

**Tech Stack:** Python 3.11, pytest, pytest-asyncio, Textual-free REPL runner

---

### Task 1: Share Built-In Command Registration Between TUI And REPL

**Files:**
- Create: `codeflow/commands/setup.py`
- Modify: `codeflow/tui/app.py`
- Modify: `codeflow/repl.py`
- Test: `tests/test_repl.py`

**Step 1: Write the failing test**

- Add a test asserting REPL command handling uses a shared registry-backed command set.
- Add a test asserting shared commands such as `/about` and `/tools` still work through the REPL path.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_repl.py -v`

**Step 3: Write minimal implementation**

- Extract shared command registration into `codeflow/commands/setup.py`.
- Update TUI and REPL to initialize their shared commands from the same helper.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_repl.py -v`

---

### Task 2: Add REPL Command Adapter And Pending Continuation Support

**Files:**
- Modify: `codeflow/repl.py`
- Test: `tests/test_repl.py`

**Step 1: Write the failing test**

- Add a test asserting `/auth` can complete as a multi-step flow in REPL.
- Add a test asserting pending command continuation takes precedence over normal prompt processing.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_repl.py -v`

**Step 3: Write minimal implementation**

- Add a REPL adapter object for shared commands.
- Add `pending_command` state and continuation routing.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_repl.py -v`

---

### Task 3: Provide Textual REPL Fallback For Stats Command

**Files:**
- Modify: `codeflow/commands/builtin.py`
- Modify: `codeflow/repl.py`
- Test: `tests/test_repl.py`

**Step 1: Write the failing test**

- Add a test asserting `/stats` in REPL returns a textual summary instead of requiring a TUI screen.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_repl.py -v`

**Step 3: Write minimal implementation**

- Detect text-mode apps in `StatsCommand` and return a textual summary.
- Expose whatever minimal stats/context access the REPL adapter needs.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_repl.py -v`

---

### Task 4: Keep REPL-Only Commands Local And Verify Final Behavior

**Files:**
- Modify: `codeflow/repl.py`
- Test: `tests/test_repl.py`

**Step 1: Write the failing test**

- Add a test asserting `/history` remains available as a REPL-local command.
- Add a test asserting unknown commands still show fuzzy suggestions from the shared registry.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_repl.py -v`

**Step 3: Write minimal implementation**

- Keep `/history` in the local path.
- Route shared command lookup and fuzzy matching through the registry.

**Step 4: Run focused tests and full verification**

Run: `pytest tests/test_repl.py -v`
Run: `pytest tests/ -v`
