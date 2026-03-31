# Bootstrap Convergence Design

## Overview

This design reduces the remaining structural drift across CodeFlow's TUI, REPL, and headless entry points. The work focuses on shared bootstrap assembly, shared tool-turn handling between Agent and SubAgent, explicit headless result semantics, safer history restoration compatibility, and regression tests for entry-point consistency.

## Goals

- Remove duplicate model/tool/agent initialization across entry points.
- Ensure `Read` and `Write` share the same read-tracker state in all real runners.
- Reduce protocol drift between `Agent` and `SubAgent` tool-call handling.
- Make headless success/failure semantics explicit without changing its normal stdout behavior.
- Tighten history compatibility fallback so real errors are not silently swallowed.
- Add tests that lock in cross-entry consistency.

## Non-Goals

- Do not redesign the command system for REPL in this round.
- Do not change product semantics for shell-mode history persistence.
- Do not redesign stats screen refresh behavior.
- Do not alter the user-facing headless stdout format beyond existing behavior.

## Approach

### Shared Bootstrap Layer

A new shared bootstrap module will build the common runtime pieces used by TUI, REPL, and headless modes:

- model client
- tool registry
- shared file read/write tracker
- skill loader
- agent instance
- project docs loading

Entry points will keep only their mode-specific wiring, callbacks, and UI concerns.

### Shared Tool-Turn Helpers

Agent and SubAgent will continue to own their high-level loops, but the protocol-sensitive pieces will move into shared helpers:

- aggregate indexed tool-call fragments from stream chunks
- normalize tool-call objects
- decode JSON arguments consistently
- standardize tool execution error messages

This keeps the architecture small while eliminating the most fragile duplication.

### Explicit Headless Results

Headless execution will return a small result object with explicit `success`, `content`, `error`, and `exit_code` fields. The CLI will still print the same content to stdout/stderr behaviorally, but exit decisions will no longer rely on empty-string truthiness.

### Safer History Compatibility

History restore will stop catching broad `TypeError` from `add_message()`. Instead it will detect whether the target supports `tool_calls` and `tool_call_id` before calling it, preserving compatibility without hiding real internal type errors.

### Regression Coverage

New tests will verify:

- shared bootstrap produces the same tool set for TUI, REPL, and headless
- `Read` and `Write` share the same tracker in real runner assembly
- headless exit semantics distinguish success from empty output and errors
- project docs load consistently through the shared bootstrap path

## Risks And Mitigation

- Shared bootstrap touches all entry points: mitigate with focused integration tests.
- Shared helper extraction could change callback order: keep high-level loops intact and only extract protocol mechanics.
- Headless result restructuring could break CLI assumptions: keep the external stdout behavior unchanged and adapt only internal status handling.
