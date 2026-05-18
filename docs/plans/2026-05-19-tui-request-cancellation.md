# TUI Request Cancellation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Run prompt requests in a cancellable background task so `Esc` can interrupt the active request and the TUI remains responsive during streaming.

**Architecture:** `CodeFlowApp` stores the active prompt request as an `asyncio.Task`. The Textual submission handler schedules the task and returns immediately. Cancellation calls `agent.cancel()`, cancels the stored task, finalizes visible partial output, and resets request state in one cleanup path.

**Tech Stack:** Python 3.11, asyncio, Textual, pytest, pytest-asyncio

---

### Task 1: Add Responsive Submission And Cancellation Tests

**Files:**
- Modify: `tests/tui/test_app_integration.py`

**Step 1: Write the failing tests**

Add tests that:
- create an app with a mock stream that yields one chunk then waits on an `asyncio.Event`;
- submit a prompt through `UserInput.MessageSubmitted`;
- assert the app is running and has an active request task while the stream is blocked;
- press `escape`;
- assert the active request task is cancelled/cleared;
- assert partial assistant content is still present and `Operation cancelled` appears in chat.

**Step 2: Run tests to verify they fail**

Run: `pytest tests/tui/test_app_integration.py -k "request_task or escape_cancels" -v`

Expected: FAIL because the app does not yet expose a request task and prompt submission awaits the whole request.

### Task 2: Schedule Prompt Requests In A Background Task

**Files:**
- Modify: `codeflow/tui/app.py`

**Step 1: Implement minimal task lifecycle**

Add `_current_request_task: asyncio.Task | None` in `CodeFlowApp.__init__`.

Add `_start_prompt_request(user_text: str)` that:
- returns if `_is_running` is true;
- creates `asyncio.create_task(self._submit_prompt_message(user_text))`;
- stores the task;
- attaches a done callback to clear the reference when complete.

Change `on_user_input_message_submitted` to schedule the task and return immediately.

**Step 2: Run responsive submission test**

Run: `pytest tests/tui/test_app_integration.py -k "request_task" -v`

Expected: PASS.

### Task 3: Cancel The Active Task From Esc

**Files:**
- Modify: `codeflow/tui/app.py`

**Step 1: Implement cancellation**

Update `action_cancel_operation()` so that when `_current_request_task` exists and is not done, it:
- calls `self.agent.cancel()`;
- calls `task.cancel()`;
- stops the status bar;
- finalizes any streaming widget;
- adds `Operation cancelled` to chat;
- leaves partial assistant content visible.

Handle `asyncio.CancelledError` in `_submit_prompt_message` separately from generic exceptions so cancellation does not render an error.

**Step 2: Run cancellation test**

Run: `pytest tests/tui/test_app_integration.py -k "escape_cancels" -v`

Expected: PASS.

### Task 4: Regression Verification

**Files:**
- Modify: none

**Step 1: Run focused TUI integration tests**

Run: `pytest tests/tui/test_app_integration.py -v`

Expected: PASS.

**Step 2: Run full test suite**

Run: `pytest tests/ -v`

Expected: PASS or report unrelated pre-existing failures with evidence.

## Commit Note

Do not commit automatically in this worktree because there are pre-existing user changes in unrelated files.
