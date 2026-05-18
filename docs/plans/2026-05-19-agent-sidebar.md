# Agent Sidebar Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a tabbed right sidebar that shows context usage, model details, files, activity, and skills.

**Architecture:** Add a dedicated `codeflow/tui/widgets/sidebar.py` module with pure state dataclasses plus a Textual widget. Wire `CodeFlowApp` to render and refresh this widget instead of mounting `PreviewWidget` directly as the right panel. Keep `PreviewWidget` as the file preview body for the `Files` tab.

**Tech Stack:** Python 3.11, Textual, Rich, pytest, pytest-asyncio.

---

### Task 1: Sidebar State And Rendering

**Files:**
- Create: `codeflow/tui/widgets/sidebar.py`
- Test: `tests/tui/test_sidebar.py`

**Steps:**
1. Write failing tests for `SidebarState`, tab defaults, context breakdown formatting, skill summaries, and activity summaries.
2. Run `pytest tests/tui/test_sidebar.py -v` and confirm failures.
3. Implement dataclasses and `AgentSidebarWidget`.
4. Run `pytest tests/tui/test_sidebar.py -v` and confirm pass.

### Task 2: App Integration

**Files:**
- Modify: `codeflow/tui/app.py`
- Modify: `codeflow/tui/widgets/__init__.py`
- Test: `tests/tui/test_app_integration.py`
- Test: `tests/tui/test_snapshots.py`

**Steps:**
1. Write failing integration tests that expect `#preview-panel` to be `AgentSidebarWidget`.
2. Run targeted integration tests and confirm failures.
3. Replace the direct preview panel mount with the sidebar and add refresh calls.
4. Run targeted integration tests and confirm pass.

### Task 3: Documentation And Snapshots

**Files:**
- Modify: `README.md`
- Modify: `AGENTS.md`
- Test: snapshot files under `tests/tui/__snapshots__/test_snapshots/`

**Steps:**
1. Update docs to describe the new sidebar tabs.
2. Run TUI snapshot tests and update snapshots if visual changes are intentional.
3. Run full regression with `pytest tests/ -v`.
