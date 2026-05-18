# System Hardening Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix the implementation gaps found in the repository review so runtime behavior, safety boundaries, and entry-point behavior are consistent and testable.

**Architecture:** Tighten existing subsystems rather than redesigning them. Each batch adds failing tests first, applies the smallest code changes needed to satisfy the intended contract, then runs focused verification before moving on.

**Tech Stack:** Python 3.11, pytest, pytest-asyncio, Textual, httpx

---

### Task 1: Harden File And Search Tools

**Files:**
- Modify: `codeflow/tools/file_ops.py`
- Modify: `codeflow/tools/search.py`
- Test: `tests/tools/test_file_ops.py`
- Test: `tests/tools/test_search.py`

**Step 1: Write failing tests**

- Add tests for absolute-path enforcement and workspace confinement.
- Add tests for `Read` offset semantics and preserved line numbers.
- Add tests for `Write` rejecting overwrite of unread existing files.
- Add tests for `LS` plain output and ignore filtering.
- Add a new `tests/tools/test_search.py` covering path boundaries, result shape, and sorting basics.

**Step 2: Run focused tests to verify failure**

Run: `pytest tests/tools/test_file_ops.py tests/tools/test_search.py -v`

**Step 3: Implement minimal production changes**

- Add shared path validation helpers in `file_ops.py` and `search.py`.
- Track file reads inside `ReadTool`/`WriteTool` instances.
- Correct line numbering behavior.
- Remove emoji prefixes from directory listings.
- Normalize search result formatting and bounds checking.

**Step 4: Re-run focused tests**

Run: `pytest tests/tools/test_file_ops.py tests/tools/test_search.py -v`

---

### Task 2: Correct Bash Tool Contract And Safety

**Files:**
- Modify: `codeflow/tools/shell.py`
- Test: `tests/tools/test_shell.py`

**Step 1: Write failing tests**

- Add tests for `workdir` support.
- Add tests for timeout units in milliseconds.
- Add tests for invalid `workdir` rejection.
- Add tests for stronger blocked-command matching on obvious dangerous variants.

**Step 2: Run focused tests to verify failure**

Run: `pytest tests/tools/test_shell.py -v`

**Step 3: Implement minimal production changes**

- Add `workdir` parameter and validation.
- Normalize timeout handling.
- Update tool description to match actual behavior.
- Tighten blocked-command matching without pretending to provide a full sandbox.

**Step 4: Re-run focused tests**

Run: `pytest tests/tools/test_shell.py -v`

---

### Task 3: Fix SubAgent Runtime Guarantees

**Files:**
- Modify: `codeflow/agent/subagent.py`
- Modify: `codeflow/agent/context.py`
- Test: `tests/agent/test_subagent.py`

**Step 1: Write failing tests**

- Add test proving configured `system_prompt` is present in built messages.
- Add test proving unauthorized tools are rejected at execution time.
- Add test proving configured timeout changes status to `timeout`.

**Step 2: Run focused tests to verify failure**

Run: `pytest tests/agent/test_subagent.py -v`

**Step 3: Implement minimal production changes**

- Set the actual system layer prompt from config during subagent initialization.
- Add explicit allowed-tool enforcement in `_execute_tool`.
- Wrap `run()` with the configured timeout while preserving existing status handling.

**Step 4: Re-run focused tests**

Run: `pytest tests/agent/test_subagent.py -v`

---

### Task 4: Repair Streaming Tool Call Assembly And Retry Isolation

**Files:**
- Modify: `codeflow/model/client.py`
- Modify: `codeflow/agent/core.py`
- Modify: `codeflow/agent/subagent.py`
- Test: `tests/model/test_client.py`
- Test: `tests/agent/test_core.py`
- Test: `tests/agent/test_subagent.py`

**Step 1: Write failing tests**

- Add model-client tests for multiple tool calls in one chunk.
- Add model-client tests for indexed interleaved tool-call fragments.
- Add retry test proving partial chunks from a failed attempt do not leak into final output.
- Add agent-level tests proving multiple tool calls are executed in the correct order.

**Step 2: Run focused tests to verify failure**

Run: `pytest tests/model/test_client.py tests/agent/test_core.py tests/agent/test_subagent.py -v`

**Step 3: Implement minimal production changes**

- Change `StreamChunk` to carry zero or more tool-call fragments.
- Aggregate tool calls by `index` during streaming.
- Buffer each client attempt until the stream completes, then emit buffered chunks.
- Update agent and subagent streaming loops to consume the new structure.

**Step 4: Re-run focused tests**

Run: `pytest tests/model/test_client.py tests/agent/test_core.py tests/agent/test_subagent.py -v`

---

### Task 5: Preserve Session Semantics In History

**Files:**
- Modify: `codeflow/agent/history.py`
- Modify: `codeflow/agent/context.py`
- Test: `tests/agent/test_history.py`

**Step 1: Write failing tests**

- Add tests for persisting and restoring assistant `tool_calls`.
- Add tests for persisting and restoring tool `tool_call_id`.
- Add tests for persisted conversation summary and file metadata.

**Step 2: Run focused tests to verify failure**

Run: `pytest tests/agent/test_history.py -v`

**Step 3: Implement minimal production changes**

- Extend session models with optional metadata fields.
- Preserve backward compatibility when loading older session files.
- Restore context objects with saved metadata.

**Step 4: Re-run focused tests**

Run: `pytest tests/agent/test_history.py -v`

---

### Task 6: Unify TUI, REPL, Headless, And Command Continuations

**Files:**
- Modify: `codeflow/tui/app.py`
- Modify: `codeflow/commands/builtin.py`
- Modify: `codeflow/commands/__init__.py`
- Modify: `codeflow/repl.py`
- Modify: `codeflow/headless.py`
- Modify: `codeflow/__main__.py`
- Test: `tests/commands/test_builtin.py`
- Test: `tests/tui/test_app_integration.py`
- Test: `tests/test_repl.py`

**Step 1: Write failing tests**

- Add TUI tests for command continuation with `/auth`.
- Add TUI tests for `/clear` clearing preview/progress state.
- Add REPL/headless tests for loading project docs and handling collaboration mode consistently.
- Add tests for exported commands matching the supported command set.
- Add tests preventing duplicate exit report output.

**Step 2: Run focused tests to verify failure**

Run: `pytest tests/commands/test_builtin.py tests/tui/test_app_integration.py tests/test_repl.py -v`

**Step 3: Implement minimal production changes**

- Add pending-command continuation handling in the TUI input flow.
- Fix `/auth` command state transitions.
- Clear all session-bound UI state on `/clear`.
- Share project-doc loading helper across entry points.
- Align REPL/headless collaboration-mode behavior with TUI expectations.
- Remove duplicate exit-report paths.

**Step 4: Re-run focused tests**

Run: `pytest tests/commands/test_builtin.py tests/tui/test_app_integration.py tests/test_repl.py -v`

---

### Task 7: Final Verification And Documentation Sync

**Files:**
- Modify: `README.md`
- Modify: `AGENTS.md`
- Modify: `docs/ARCHITECTURE.md`

**Step 1: Update docs to match behavior**

- Document `Bash` as non-persistent with `workdir` support.
- Document shared project-doc loading and collaboration-mode behavior.
- Update architecture notes where history metadata and subagent behavior changed.

**Step 2: Run full verification**

Run: `pytest tests/ -v`

**Step 3: Spot-check runtime entry points**

Run: `python3 -m codeflow --help`

**Step 4: Summarize any residual risks**

- Note any intentionally non-sandboxed shell limitations.
- Note any backwards-compatibility handling for old history files.
