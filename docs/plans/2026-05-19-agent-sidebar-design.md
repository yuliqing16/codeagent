# Agent Sidebar Design

## Goal

Replace the low-value right-side preview-only panel with a tabbed agent sidebar that keeps useful runtime information visible on wide terminals.

## Chosen Approach

Use a medium-scope sidebar redesign. Add an `AgentSidebarWidget` with four tabs:

- `Overview`: context usage, model, mode, session, and health.
- `Files`: loaded files and the existing file preview.
- `Activity`: recent tool calls and API usage.
- `Skills`: loaded skills and their activation metadata.

The existing `PreviewWidget` remains the file preview renderer inside the `Files` tab. This keeps syntax-highlighted file preview behavior intact while making the default sidebar useful even before any file is opened.

## Data Sources

- Context usage and layer breakdown: `agent.context`
- Model and API endpoint: `model_client` and `settings.model`
- Skills: `agent.skills.skills`
- Tool/API usage: `get_stats()`
- Collaboration mode: `collaboration_mode`
- Current file preview: `PreviewWidget`

## Refresh Points

The app refreshes sidebar state after mount, model changes, mode changes, context clear, file preview updates, tool start/end, prompt completion, and shell command completion.

## Responsive Behavior

Wide terminals show the sidebar. Narrow terminals keep the chat-first single-column layout and hide the sidebar without clearing sidebar state.

## Testing

Tests cover pure sidebar state formatting, tab switching, app mounting, responsive hiding, file preview preservation, and refresh behavior after model/mode/context changes.
