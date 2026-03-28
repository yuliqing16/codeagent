# Plan And Build Modes Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add separate `Plan` and `Build` collaboration modes to the TUI while keeping `prompt`, `command`, and `shell` input channels available in both modes.

**Architecture:** Keep collaboration mode as app/agent state separate from `UserInput` mode. `Plan` mode changes agent prompt/tool exposure and adds plan-specific UI widgets for full-plan replacement and interactive decisions, while the existing input widget continues to own prompt/command/shell behavior.

**Tech Stack:** Python, Textual, pytest, pytest-asyncio

---

### Task 1: Collaboration Mode State And Agent Plumbing

**Files:**
- Create: `codeflow/collaboration.py`
- Modify: `codeflow/agent/context.py`
- Modify: `codeflow/agent/core.py`
- Modify: `codeflow/tools/registry.py`
- Test: `tests/agent/test_context.py`
- Test: `tests/agent/test_core.py`

**Step 1: Write the failing tests**

Add tests for:
- extra system prompts in rendered messages
- filtered tool exposure for a request
- blocked tool execution when a filtered-out tool is called

**Step 2: Run test to verify it fails**

Run: `pytest tests/agent/test_context.py tests/agent/test_core.py -v`
Expected: FAIL on missing collaboration-mode-aware APIs

**Step 3: Write minimal implementation**

Add collaboration mode enum/helpers plus optional per-request system overlays and allowed tool filtering.

**Step 4: Run test to verify it passes**

Run: `pytest tests/agent/test_context.py tests/agent/test_core.py -v`
Expected: PASS

### Task 2: TUI Mode Switching And Mode Hint

**Files:**
- Modify: `codeflow/tui/app.py`
- Modify: `codeflow/tui/widgets/input.py`
- Test: `tests/tui/test_input_mode.py`
- Test: `tests/tui/test_app_integration.py`

**Step 1: Write the failing tests**

Add tests for:
- default collaboration mode
- `Shift+Tab` cycling `Build`/`Plan`
- mode hint text updating independently of prompt/command/shell

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_app_integration.py -v`
Expected: FAIL on missing collaboration mode UI

**Step 3: Write minimal implementation**

Add app-level collaboration mode state, a hidden footer binding for `shift+tab`, and a hint row under the input box.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_input_mode.py tests/tui/test_app_integration.py -v`
Expected: PASS

### Task 3: Plan Card And Decision Selector

**Files:**
- Modify: `codeflow/tui/widgets/chat.py`
- Modify: `codeflow/tui/app.py`
- Test: `tests/tui/test_chat.py`
- Test: `tests/tui/test_app_integration.py`

**Step 1: Write the failing tests**

Add tests for:
- parsing assistant `plan` blocks into a dedicated card
- replacing the current visible plan card with the latest full plan
- parsing assistant `decision` blocks into a selectable widget
- normal option submit and custom-input submit flows

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_chat.py tests/tui/test_app_integration.py -v`
Expected: FAIL on missing widgets / events

**Step 3: Write minimal implementation**

Add plan/decision parsing helpers, new widgets, and app handlers that turn selections into follow-up user messages.

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_chat.py tests/tui/test_app_integration.py -v`
Expected: PASS

### Task 4: Docs And Verification

**Files:**
- Modify: `README.md`
- Modify: `AGENTS.md`
- Test: `tests/tui/test_snapshots.py`

**Step 1: Update docs**

Document:
- `Plan` vs `Build`
- `Shift+Tab`
- plan card / decision selector behavior

**Step 2: Refresh visual coverage if needed**

Run: `pytest tests/tui/test_snapshots.py -v --snapshot-update`

**Step 3: Full verification**

Run: `pytest tests/ -v`
Run: `python3 -m codeflow --help`

**Step 4: Review against requirements**

Confirm:
- prompt/command/shell still work in both collaboration modes
- plan mode only changes agent behavior, not input channels
- latest plan replaces previous visible plan card
