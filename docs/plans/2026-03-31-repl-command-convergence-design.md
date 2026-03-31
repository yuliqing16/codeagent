# REPL Command Convergence Design

## Overview

This design converges the REPL slash-command system with the existing `CommandRegistry` and `BaseCommand` infrastructure already used by the TUI. The goal is to eliminate duplicate command definitions while preserving REPL-specific interaction patterns such as text-only output, command continuation via plain input, and local-only commands like `/history`.

## Goals

- Reuse the shared slash-command definitions in REPL.
- Remove the hardcoded REPL command dispatch table for shared commands.
- Support multi-step commands like `/auth` in REPL using the existing `CommandResult(require_input=True, prompt=...)` protocol.
- Provide a text-mode REPL implementation for commands that currently assume TUI, especially `/stats`.
- Keep truly REPL-specific commands local to REPL.

## Non-Goals

- Do not force REPL to emulate TUI screens or widgets.
- Do not redesign the entire command API.
- Do not remove REPL-specific `/history` behavior.

## Approach

### Shared Registry Loader

A shared command registration helper will define the common built-in commands once. TUI and REPL will both consume it. This keeps command naming, descriptions, and availability aligned.

### REPL Command Adapter

REPL will introduce a lightweight adapter object that supplies the subset of app-facing APIs needed by `BaseCommand` implementations:

- `settings`
- `model_client`
- `tools`
- `agent`
- `set_current_model()`
- `action_clear_context()`
- `exit()`
- `get_basic_stats()` for textual stats output

The adapter allows command objects to run in REPL without importing TUI widgets or screens.

### REPL Continuation Flow

REPL will store a pending command when a command returns `require_input=True`. The next plain input line will be routed back into that command as continuation input rather than treated as a normal prompt message. This mirrors the TUI contract while keeping REPL interaction natural.

### Textual Stats Fallback

`StatsCommand` will continue to open the TUI screen when the app supports it. In REPL, it will render a textual summary using already-available stats/context/session data instead of failing or pretending the feature is unavailable.

### REPL-Only Commands

`/history` remains local to REPL. It is intentionally outside the shared registry because it depends on readline state and has no TUI equivalent.

## Testing Strategy

- Add REPL tests proving shared commands are sourced from the registry.
- Add REPL tests for `/auth` multi-step completion.
- Add REPL tests for `/stats` textual fallback.
- Keep `/history` covered as a REPL-local command.

## Risks And Mitigation

- Some commands may still assume TUI internals: mitigate with a minimal adapter and explicit fallbacks.
- Multi-step command continuation could interfere with normal prompt handling: mitigate with focused tests for pending-command precedence and exit/reset behavior.
