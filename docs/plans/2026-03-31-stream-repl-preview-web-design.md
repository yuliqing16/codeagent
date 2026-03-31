# Stream REPL Preview Web Design

## Overview

This design fixes four behavior gaps that were discovered during repository review: pseudo-streaming in the model client, missing REPL settings persistence, preview sidebar regression, and optional-at-runtime web tool dependencies. The work keeps the current architecture intact and narrows changes to the existing model, REPL, preview widget, tests, and packaging metadata.

## Goals

- Make `OpenAIClient.stream()` behave like a real streaming API.
- Preserve retry behavior only before any chunk has been emitted.
- Persist `/auth` and `/model` changes from REPL the same way TUI already does.
- Fix the preview sidebar regression rather than masking it with a snapshot refresh.
- Make `WebFetch` dependencies available in the default install path.

## Non-Goals

- Do not redesign `CodeFlowApp` in this batch.
- Do not change user-facing command syntax.
- Do not introduce a more complex retry protocol such as resumable streaming.

## Approach

### Streaming Semantics

`OpenAIClient.stream()` will forward chunks immediately as they arrive. Retry remains enabled only until the first chunk is emitted to the caller. If a failure happens after output has already been emitted, the error will propagate instead of silently restarting and changing the visible transcript.

### REPL Persistence

REPL command execution will call the same `save_settings()` helper used by TUI after `/model` succeeds or after `/auth` finishes its multi-step flow. This keeps cross-entry behavior consistent with a minimal change in the shared command rendering path.

### Preview Sidebar

The preview widget will keep a stable header and body structure instead of repeatedly removing and remounting all children. This should eliminate the current snapshot drift and reduce rendering fragility while preserving the existing visuals.

### Web Tool Dependencies

`aiohttp` and `html2text` will be added to the main project dependencies so `WebFetch` works in a normal install. The existing import-error fallback remains as a defensive message for incomplete environments.

## Testing Strategy

- Add failing tests first for streaming retry boundaries.
- Add REPL tests for settings persistence.
- Reproduce the preview regression with targeted widget and snapshot tests.
- Verify dependency metadata directly in `pyproject.toml` and through the existing test suite.
