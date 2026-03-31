# Stats Screen Refresh Design

## Overview

This design makes the stats experience real and consistent across TUI and REPL. The work introduces a shared stats provider so both `StatsCommand` and `StatsScreen` consume the same schema, and it upgrades `StatsScreen` refresh from a mostly local UI action into a reliable full-data refresh path.

## Goals

- Centralize stats-data collection in one shared provider.
- Keep TUI screen and REPL text-mode stats output on the same schema.
- Make `StatsScreen` refresh support fresh data updates repeatedly without stale rows or stale styling.
- Preserve the current `/stats` entry point.

## Non-Goals

- Do not add automatic background refresh.
- Do not redesign stats into a permanent side panel.
- Do not change the meaning of existing stats fields beyond consistency improvements.

## Approach

### Shared Provider

Introduce a shared stats context module that converts the current app/runner state into a stable `stats_data` structure. `StatsCommand` will stop building the structure inline and instead call this provider. Both TUI and REPL outputs will therefore read from the same source of truth.

### Reliable Refresh

`StatsScreen` will accept a refresh callback that may be synchronous or asynchronous. Refresh will:

- fetch fresh stats
- replace `stats_data`
- update basic text
- clear and rebuild tables
- reset progress bar warning/error classes before applying current state

This removes stale UI artifacts and allows repeated refresh operations without duplicate table columns or style accumulation.

### Text And Screen Consistency

The REPL textual stats output will continue to be a compact rendering, but it will format the same provider-backed data that the TUI screen uses. This prevents stats drift between entry points.

## Testing Strategy

- Add tests for provider output shape.
- Add tests for `StatsScreen.update_stats()` and repeated refreshes.
- Add tests proving warning/error classes change correctly after refresh.
- Keep command-level tests proving `/stats` still works in both TUI and REPL modes.

## Risks And Mitigation

- Textual widget state can retain old table columns and classes: mitigate with explicit reset logic in refresh/update paths.
- Async refresh callbacks can complicate the screen action path: keep the refresh action focused and accept either sync or async return values.
