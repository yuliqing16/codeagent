# Shell Event Semantics Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Persist shell activity as session events while keeping it out of the agent conversation context.

**Architecture:** Extend session messages with a lightweight event kind, update TUI shell submission persistence to use it, and restrict history restoration to chat messages only. Keep the visible TUI behavior unchanged.

**Tech Stack:** Python 3.11, pytest, Textual

---

### Task 1: Extend Session Messages With Shell Event Kind

**Files:**
- Modify: `codeflow/agent/history.py`
- Test: `tests/agent/test_history.py`

**Step 1: Write the failing test**

- Add a test asserting shell events are persisted with `kind="shell"`.
- Add a test asserting old chat messages still default to `kind="chat"`.

**Step 2: Run test to verify it fails**

Run: `pytest tests/agent/test_history.py -v`

**Step 3: Write minimal implementation**

- Extend `SessionMessage` with `kind`.
- Preserve backward-compatible loading with default `kind="chat"`.

**Step 4: Run test to verify it passes**

Run: `pytest tests/agent/test_history.py -v`

---

### Task 2: Keep Shell Events Out Of Context Restore

**Files:**
- Modify: `codeflow/agent/history.py`
- Test: `tests/agent/test_history.py`

**Step 1: Write the failing test**

- Add a test asserting `restore_to_context()` ignores shell events.

**Step 2: Run test to verify it fails**

Run: `pytest tests/agent/test_history.py -v`

**Step 3: Write minimal implementation**

- Skip `kind="shell"` records during context restore.

**Step 4: Run test to verify it passes**

Run: `pytest tests/agent/test_history.py -v`

---

### Task 3: Persist Shell Events From TUI Without Polluting Agent Context

**Files:**
- Modify: `codeflow/tui/app.py`
- Test: `tests/tui/test_app_integration.py`

**Step 1: Write the failing test**

- Add a test asserting shell submission writes shell event records to session history.
- Add a test asserting shell submission does not add user/system shell messages to `agent.context.messages`.

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_app_integration.py -v -k "shell"`

**Step 3: Write minimal implementation**

- Record shell input/output to session history with `kind="shell"`.
- Keep shell activity out of agent conversation context.

**Step 4: Run focused tests and full verification**

Run: `pytest tests/agent/test_history.py tests/tui/test_app_integration.py -v -k "shell or history"`
Run: `pytest tests/ -v`
