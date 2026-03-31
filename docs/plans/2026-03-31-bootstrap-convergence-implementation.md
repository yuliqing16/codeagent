# Bootstrap Convergence Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Converge the remaining duplicated runtime bootstrap and execution semantics across TUI, REPL, and headless while preserving existing user-visible behavior.

**Architecture:** Introduce a shared bootstrap module and a small set of shared execution helpers. Keep UI and runner-specific behavior at the edge, but centralize protocol-sensitive logic and cross-entry defaults so future changes do not drift again.

**Tech Stack:** Python 3.11, pytest, pytest-asyncio, Textual, httpx

---

### Task 1: Introduce Shared Bootstrap For Model, Tools, Agent, And Project Docs

**Files:**
- Create: `codeflow/bootstrap.py`
- Modify: `codeflow/tui/app.py`
- Modify: `codeflow/repl.py`
- Modify: `codeflow/headless.py`
- Test: `tests/test_bootstrap.py`

**Step 1: Write the failing test**

- Add tests asserting bootstrap builds the same tool names for TUI/REPL/headless usage.
- Add tests asserting `Read` and `Write` share the same tracker when created through bootstrap.
- Add tests asserting bootstrap loads `AGENTS.md` into the returned agent context.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_bootstrap.py -v`

**Step 3: Write minimal implementation**

- Add a shared bootstrap function returning model client, tool registry, skill loader, and agent.
- Create shared read/write tracker wiring in one place.
- Update TUI/REPL/headless to consume the shared bootstrap.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_bootstrap.py -v`

---

### Task 2: Extract Shared Tool-Turn Helpers For Agent And SubAgent

**Files:**
- Create: `codeflow/agent/tool_execution.py`
- Modify: `codeflow/agent/core.py`
- Modify: `codeflow/agent/subagent.py`
- Test: `tests/agent/test_core.py`
- Test: `tests/agent/test_subagent.py`

**Step 1: Write the failing test**

- Add tests asserting Agent and SubAgent normalize malformed tool arguments the same way.
- Add tests asserting indexed tool-call aggregation yields the same ordered tool calls through the shared helper.

**Step 2: Run test to verify it fails**

Run: `pytest tests/agent/test_core.py tests/agent/test_subagent.py -v`

**Step 3: Write minimal implementation**

- Move tool-call aggregation and argument parsing into shared helper functions.
- Keep runner-specific callbacks and context writes in place.

**Step 4: Run test to verify it passes**

Run: `pytest tests/agent/test_core.py tests/agent/test_subagent.py -v`

---

### Task 3: Make Headless Result Semantics Explicit

**Files:**
- Modify: `codeflow/headless.py`
- Modify: `codeflow/__main__.py`
- Test: `tests/test_headless.py`

**Step 1: Write the failing test**

- Add tests asserting headless returns structured success for normal output.
- Add tests asserting empty successful content is still distinguishable from error.
- Add tests asserting CLI exit decisions are based on explicit status, not string truthiness.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_headless.py -v`

**Step 3: Write minimal implementation**

- Introduce a small headless result dataclass.
- Update `HeadlessRunner.run()` to return explicit result data.
- Update `__main__.py` to use `exit_code` rather than truthiness.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_headless.py -v`

---

### Task 4: Tighten History Compatibility Restore

**Files:**
- Modify: `codeflow/agent/history.py`
- Test: `tests/agent/test_history.py`

**Step 1: Write the failing test**

- Add a test asserting compatibility fallback still works for a legacy context manager.
- Add a test asserting internal `TypeError` from `add_message()` is not swallowed by compatibility logic.

**Step 2: Run test to verify it fails**

Run: `pytest tests/agent/test_history.py -v`

**Step 3: Write minimal implementation**

- Replace broad `TypeError` fallback with explicit signature/capability detection.

**Step 4: Run test to verify it passes**

Run: `pytest tests/agent/test_history.py -v`

---

### Task 5: Add Entry-Consistency Regression Coverage And Full Verification

**Files:**
- Modify: `tests/test_repl.py`
- Modify: `tests/tui/test_app_integration.py`
- Modify: `tests/test_headless.py`

**Step 1: Write the failing test**

- Add tests asserting bootstrap-backed runners expose the same core tools.
- Add tests asserting headless and REPL both load project docs through the shared path.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_bootstrap.py tests/test_repl.py tests/test_headless.py tests/tui/test_app_integration.py -v`

**Step 3: Write minimal implementation**

- Fix any remaining entry drift exposed by the tests.

**Step 4: Run focused tests and then full verification**

Run: `pytest tests/test_bootstrap.py tests/test_repl.py tests/test_headless.py tests/tui/test_app_integration.py -v`
Run: `pytest tests/ -v`
Run: `python3 -m codeflow --help`
