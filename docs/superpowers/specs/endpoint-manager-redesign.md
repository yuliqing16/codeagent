# Endpoint Manager UI Redesign

**Date:** 2026-05-24
**Status:** Approved

## Problem

The current `EndpointManagerScreen` (`/auth`, `/endpoints`) has poor UX:
- Cluttered layout with cramped buttons and excessive form spacing
- Fixed 96x34 modal with left list + right form feels unbalanced
- No API key visibility toggle
- Subtle active endpoint indicator (plain `*` prefix)
- Request Params JSON takes too much vertical space (5-line TextArea)
- Delete without confirmation, no unsaved-changes warning on dismiss

## Design

### Layout

```
┌─────────────── Model Endpoints ───────────────┐
│ ┌────────────┐ ┌─────────────────────────────┐ │
│ │▶ openai    │ │ ID      [openai-main______] │ │
│ │  anthropic │ │ Name    [OpenAI Main______] │ │
│ │  local     │ │ URL     [https://api.open..] │ │
│ │            │ │ Key     [sk-•••••••••] [👁]  │ │
│ │            │ │ Proto   [▾ Chat Completions] │ │
│ │            │ │ Model   [gpt-4o____________] │ │
│ │            │ │ ☑ Enabled                    │ │
│ ├────────────┤ │ Params  [{...}]              │ │
│ │[+New][Del] │ └─────────────────────────────┘ │
│ └────────────┘ [Save] [Activate] [Close]       │
└────────────────────────────────────────────────┘
```

### Left Pane (14 cols)

- Narrow sidebar showing only endpoint names
- Active endpoint marked with `▶` prefix (bold/highlighted)
- Inactive items shown with leading spaces
- Bottom section separated by divider: `[+New]` and `[Delete]` buttons side by side
- List uses `ListView` with compact single-line items

### Right Pane (1fr)

- Form fields use label-input same-line layout: `Label  [Input___________]`
- Label width fixed at 8 chars for alignment
- Fields in order: ID, Name, Base URL, API Key, Protocol, Default Model, Enabled checkbox, Params JSON
- **API Key**: password input + small toggle button to show/hide
- **Protocol**: Select widget (Chat Completions / Responses)
- **Params JSON**: Single-line Input field (collapsed). Clicking or pressing Enter opens a TextArea popup for editing. On popup close, the value is serialized back to the single-line display.
- Checkbox "Enabled" on its own line after Default Model

### Bottom Bar

- Three buttons in a row: `Save`, `Activate` (set current), `Close`
- Buttons have consistent spacing via Horizontal container

### Behavior Changes

- **Delete confirmation**: Pressing Delete shows a simple confirmation notification or requires double-press within 2 seconds
- **Unsaved changes**: Track dirty state; warn on Close/Escape if form has unsaved edits
- **Live list update**: When user edits endpoint name/ID in form, the left pane list updates immediately (not just on Save)

## Implementation Notes

- File: `codeflow/tui/screens/model_select.py` — `EndpointManagerScreen` class
- CSS: inline CSS string in the class
- New widgets needed: API key toggle button, params JSON expand popup
- Dialog size: reduce from 96x34 to ~80x28 to fit new compact layout
- All existing functionality preserved (new, delete, save, set-current, list selection)
