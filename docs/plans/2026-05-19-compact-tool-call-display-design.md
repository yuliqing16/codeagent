# Compact Tool Call Display Design

## Goal

Simplify TUI tool call rendering so the chat stream stays readable during active agent work.

## Design

Tool calls remain separate chat events, but each event renders as one compact line in the style of Claude Code. The line includes status, tool name, a concise target derived from arguments, elapsed time after completion, and a short result summary.

Successful calls do not render raw tool output in the chat stream. Long file contents, shell output, and search results are summarized as line and character counts. Failed calls show a short first-line error summary so failures are visible without expanding a card.

The change is presentation-only. Agent execution, context accounting, progress panel updates, session persistence, and file-context synchronization continue to use the full tool result.

## Testing

Widget tests cover one-line rendering for running, success, long-output, and error states. Existing integration tests should continue to pass because the app still mounts and updates `ToolCallWidget` instances through the same start/end callbacks.
