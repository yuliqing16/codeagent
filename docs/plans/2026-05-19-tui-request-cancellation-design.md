# TUI Request Cancellation Design

## Goal

Keep the Textual UI responsive while an agent request is running, and let `Esc` cancel the active request without discarding content that has already streamed into chat.

## Current Problem

Prompt submission awaits `agent.process(...)` directly inside the Textual message handler. While that coroutine is active, the app can still await network and tool operations, but the submission handler owns the request lifecycle and does not expose a cancellable task to the rest of the app. `action_cancel_operation()` calls `agent.cancel()`, yet it cannot reliably interrupt a stream that is waiting on the model client. The same coupling explains resize and scroll responsiveness problems during long requests.

## Recommended Architecture

Prompt submission should schedule the request as an `asyncio.Task` and return immediately to Textual. The app stores the current request task and continues using `_is_running` as the public running guard. `Esc` and `Ctrl+C` cancel that task and call `agent.cancel()` so both cooperative agent checks and asyncio cancellation are covered.

The request task owns final cleanup: stop the status bar, finish any streaming widget, reset request state, and clear the current task reference. Cancellation keeps already streamed assistant text visible by finalizing the streaming widget, then the action adds an `Operation cancelled` system message.

## UI Semantics

- Submitting a prompt while a request is running is ignored.
- `Esc` with no active request keeps the existing input-clearing behavior.
- `Esc` during a request cancels the active task.
- Partial assistant content remains in chat after cancellation.
- A system message reports `Operation cancelled`.
- Resize and scroll events can be processed because prompt submission no longer blocks the event handler.

## Testing

Add TUI integration tests that use a model stream blocked on an `asyncio.Event`. The tests should prove prompt submission returns while the stream is still pending, `Esc` cancels the active task, and streamed content remains in the chat after cancellation.

## Implementation Notes

Existing user changes in the worktree are unrelated. This work should touch only TUI request handling, tests, and these plan documents.
