# Shell Event Semantics Design

## Overview

This design resolves the remaining ambiguity around shell command handling. Shell execution should remain visible to the user and recoverable in session history, but it should not pollute the agent's conversation context. The work introduces explicit shell-event semantics in persisted history while preserving the current UI experience.

## Goals

- Treat shell execution as a session event, not an assistant conversation turn.
- Keep shell input/output visible in the TUI chat transcript.
- Persist shell activity in session history so it can be reviewed later.
- Prevent shell records from being restored into `agent.context` conversation messages.

## Non-Goals

- Do not make the model automatically see shell history.
- Do not add shell-mode search, filtering, or replay features.
- Do not add new headless shell interaction modes.

## Approach

### Session Event Typing

Session messages will gain a lightweight `kind` field. Normal chat continues using `kind="chat"` by default. Shell command lines and shell results will be stored as `kind="shell"`.

### TUI Behavior

TUI will continue to render shell input and output in the chat panel, but when persisting history it will mark them as shell events. These events remain part of the visible session record while staying outside the agent conversation context.

### Restore Behavior

`SessionManager.restore_to_context()` will only restore `kind="chat"` messages into `ContextManager`. Shell events remain in saved session history for UI/session purposes but are intentionally excluded from model-facing context reconstruction.

## Testing Strategy

- Add tests for saving shell events to session history.
- Add tests proving shell events are skipped during context restore.
- Add TUI integration tests proving shell submission persists shell history but does not add agent conversation messages.

## Risks And Mitigation

- History schema change: mitigate with defaults so older sessions still load as `kind="chat"`.
- UI/history mismatch: mitigate by preserving current visible chat behavior while making persistence semantics explicit.
