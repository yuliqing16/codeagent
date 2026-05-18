# Compact Tool Call Display Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Render TUI tool calls as one-line summaries instead of verbose cards with args and results.

**Architecture:** Keep `ToolCallWidget` as the presentation boundary used by `CodeFlowApp._on_tool_start()` and `_on_tool_end()`. Replace the multi-child args/result layout with a single `Static` line that updates from running to completed state while preserving full result data on the widget for existing app logic.

**Tech Stack:** Python, Textual, Rich `Text`, pytest.

---

### Task 1: Add Failing Widget Tests

**Files:**
- Modify: `tests/tui/test_tool_call.py`
- Modify: `codeflow/tests/tui/test_tool_call.py`

**Steps:**
1. Add tests that assert running, success, long-output, and error tool calls expose a one-line summary.
2. Run `pytest tests/tui/test_tool_call.py -v`.
3. Confirm the new tests fail because the compact summary API/rendering does not exist yet.

### Task 2: Implement Compact Tool Summary Rendering

**Files:**
- Modify: `codeflow/tui/widgets/tool_call.py`

**Steps:**
1. Replace the verbose card CSS with compact one-line styling.
2. Build a concise target string from common arguments such as `file_path`, `path`, `pattern`, `command`, `query`, and `todos`.
3. On success, summarize result size instead of rendering raw result content.
4. On error, show a short first-line error summary.
5. Preserve `call_id`, `tool_name`, `args`, `status`, `result`, `elapsed_ms`, and `truncated` properties for callers and tests.

### Task 3: Verify

**Files:**
- Modify if needed: `README.md`
- Modify if needed: `AGENTS.md`

**Steps:**
1. Run `pytest tests/tui/test_tool_call.py -v`.
2. Run `pytest tests/ -v`.
3. Start-check the app with a bounded command such as `timeout 5 python3 -m codeflow`.
4. Update docs if the current TUI behavior description needs the compact tool-call display called out.
