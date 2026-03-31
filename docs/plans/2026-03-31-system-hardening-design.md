# System Hardening And Consistency Design

## Overview

This design closes the gaps between CodeFlow's documented behavior and its actual runtime behavior. The work focuses on tool safety, subagent correctness, streaming reliability, history fidelity, and cross-entry consistency between TUI, REPL, and headless modes.

## Goals

- Enforce tool safety in code, not only in tool descriptions.
- Make SubAgent configuration effective at runtime.
- Correct streaming tool-call assembly and retry behavior.
- Persist enough history state to restore semantically equivalent sessions.
- Remove major behavior drift between TUI, REPL, and headless entry points.

## Non-Goals

- Do not introduce a persistent shell session.
- Do not redesign the entire command system or UI architecture.
- Do not add new product features unrelated to the review findings.

## Approach

### Tool Safety

All filesystem-oriented tools will enforce absolute paths and workspace confinement. `Read` will treat `offset` as a 1-based starting line number and preserve original line numbers in output. `Write` will track previously-read files in-process and reject overwriting existing files that were not read first. `LS`, `Glob`, and `Grep` behavior will be normalized around the same workspace boundary.

`Bash` will remain a single-command execution tool, but its contract will be corrected: timeout is supplied in milliseconds, `workdir` is supported explicitly, and the description will no longer claim a persistent shell session. Safety checks will remain intentionally simple but will be tightened enough to reject clearly dangerous command forms and invalid working directories.

### SubAgent And Streaming Correctness

Subagents will initialize their context with the configured system prompt instead of mutating an unused instance attribute. Allowed tools will be validated both when exposing specs to the model and immediately before execution. The configured timeout will wrap the full subagent run path.

Streaming tool-call assembly will move from a single-current-call model to indexed aggregation so multiple tool calls and interleaved fragments can be reconstructed correctly. Retry behavior will be updated so a failed streaming attempt does not leak partial chunks into the caller's final state.

### History Fidelity

Session persistence will store assistant tool calls, tool message linkage, conversation summaries, and file metadata required for meaningful restoration. Session restore will recreate context objects with the preserved metadata rather than reducing history to role/content text only.

### Entry Consistency

TUI, REPL, and headless runners will share project-document loading and collaboration-mode handling. `/auth` will become a real multi-step command flow in the TUI command path. `/clear` will clear all session-bound UI state, not just the chat log. Command exports and help surfaces will be aligned with the registered command set.

## Testing Strategy

- Add failing tests first for each corrected contract.
- Prefer focused tests around runtime guarantees: path boundaries, tool authorization, tool-call reconstruction, retry isolation, persisted metadata, and multi-step command continuation.
- Run targeted test files per batch, then the full `pytest tests/ -v` suite.

## Risks And Mitigation

- Broad changes may affect many fixtures: mitigate with batch-wise TDD and targeted verification.
- History schema changes may require backward-compatible loading of older sessions: use optional fields and sensible defaults.
- Tightening tool validation may break permissive tests: update tests to match the documented contracts.
