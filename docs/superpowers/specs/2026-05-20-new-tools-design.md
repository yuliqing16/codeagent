# CodeFlow New Tools Design

Date: 2026-05-20

## Summary

Add 4 tools to CodeFlow that are standard in modern code agents (Claude Code, OpenAI Codex):
Agent (subagent dispatch), AskUserQuestion (user interaction), Bash background + Monitor (long-running processes), and EnterPlanMode/ExitPlanMode (autonomous mode switching).

## Current State

CodeFlow has 12 tools: Read, Write, Edit, MultiEdit, LS, Bash, Glob, Grep, WebFetch, WebSearch, TodoWrite, Skill.

Missing capabilities compared to Claude Code / Codex:
- Model cannot dispatch subagents as a tool call
- Model cannot ask the user clarifying questions mid-task
- Bash only runs synchronously; no way to start dev servers or monitor output
- Plan/Build mode switching is TUI-only; model cannot autonomously enter Plan mode

## Tool 1: Agent

**Purpose**: Let the model dispatch subagent tasks autonomously.

**Parameters**:
- `task` (string, required): Task description for the subagent
- `system_prompt` (string, optional): Override subagent system prompt; defaults to a general coding assistant prompt
- `tools` (array[string], optional): Allowed tool names; defaults to all tools
- `max_turns` (number, optional, default=10): Maximum tool-calling turns
- `timeout` (number, optional, default=300): Timeout in seconds

**Behavior**:
1. Creates a `SubAgent` with the parent's `model_client` and `tool_registry`
2. Runs the subagent to completion (blocking from the model's perspective)
3. Returns a bridge summary: task ID, tools used, final result (truncated to 2000 chars)
4. If the subagent fails/times out, returns the error message
5. Multiple Agent calls in the same model turn run in parallel via asyncio

**File**: `codeflow/tools/agent_tool.py` (new)

**Integration**:
- Registered in `bootstrap.py` alongside other tools
- Needs a reference to the parent `Agent` (for `model_client` and `tool_registry`)
- Collaboration mode: allowed in BUILD, blocked in PLAN

## Tool 2: AskUserQuestion

**Purpose**: Let the model ask the user clarifying questions during a task.

**Parameters**:
- `questions` (array[object], required): List of question objects
  - `question` (string, required): Full question text
  - `header` (string, required): Short label, max 30 chars
  - `options` (array[object], optional): Choice list
    - `label` (string, required): Display text, 1-5 words
    - `description` (string, optional): Explanation
  - `multiple` (boolean, optional, default=false): Allow multi-select

**Behavior**:
1. Sends question data to the TUI via `on_user_question` callback
2. TUI renders a selection UI (single/multi choice + custom input)
3. Returns user's selection(s) as an array of labels
4. If no callback is registered (headless mode), returns a prompt for the user to answer via normal input
5. Timeout: 300s; on timeout returns "User did not respond"

**File**: `codeflow/tools/question.py` (new)

**Integration**:
- Registered in `bootstrap.py`
- `Agent.__init__` gets optional `on_user_question` callback
- TUI implements the callback to render interactive selection
- Collaboration mode: allowed in both BUILD and PLAN

## Tool 3: Bash Background + Monitor

### 3a: Bash `run_in_background` extension

**New parameter on BashTool**:
- `run_in_background` (boolean, optional, default=false): Run command in background

**Behavior when `run_in_background=true`**:
1. Start the subprocess without waiting for completion
2. Return immediately with format: `Background task started: bg:<task_id>`
3. stdout/stderr are buffered in memory (capped at 1MB total)
4. Task ID is tracked in a shared `BackgroundTaskManager`

### 3b: Monitor tool

**Purpose**: Read output from and control background tasks.

**Parameters**:
- `action` (enum, required): One of `read`, `stop`, `list`
- `task_id` (string, optional): Background task ID (required for read/stop)
- `lines` (number, optional, default=50): Number of recent lines to read
- `signal` (string, optional, default="SIGTERM"): Signal for stop action

**Behavior**:
- `read`: Returns the last N lines of stdout/stderr from a background task, plus process status (running/stopped/exit code)
- `stop`: Sends the specified signal to the background process, returns confirmation
- `list`: Returns all background task IDs with their status and command

**File**: `codeflow/tools/shell.py` (extend BashTool) + `codeflow/tools/monitor.py` (new)

**Integration**:
- `BackgroundTaskManager` is a shared object created in `build_runtime()`, passed to both `BashTool` and `MonitorTool`
- Registered in `bootstrap.py`
- Collaboration mode: Bash background allowed in BUILD only; Monitor allowed in BUILD and PLAN

## Tool 4: EnterPlanMode / ExitPlanMode

**Purpose**: Let the model autonomously switch between Build and Plan modes.

### EnterPlanMode

**Parameters**: (none)

**Behavior**:
1. Switches `Agent.collaboration_mode` to `CollaborationMode.PLAN`
2. Subsequent tool calls are restricted to PLAN-mode tools (Read, LS, Glob, Grep, WebFetch, WebSearch, TodoWrite)
3. Returns confirmation: "Switched to Plan mode. Only read-only tools are now available."

### ExitPlanMode

**Parameters**:
- `plan` (string, required): The plan content to submit when exiting Plan mode

**Behavior**:
1. Switches `Agent.collaboration_mode` to `CollaborationMode.BUILD`
2. Injects the plan content into the context as a system overlay tagged `plan:exit`
3. Returns confirmation: "Switched to Build mode. Plan has been recorded."

**File**: `codeflow/tools/plan_mode.py` (new)

**Integration**:
- Both tools need a reference to the parent `Agent` to call `set_collaboration_mode()`
- Add `set_collaboration_mode()` method to `Agent`
- The mode change takes effect on the NEXT model turn (current turn's tool list is already fixed)
- Registered in `bootstrap.py`
- Collaboration mode: allowed in both BUILD and PLAN

## Architecture Notes

### Agent Reference Pattern

`AgentTool`, `EnterPlanMode`, and `ExitPlanMode` all need a reference to the parent `Agent`. Pattern:

```python
class AgentTool(BaseTool):
    def __init__(self, agent: "Agent"):
        self._agent = agent
```

This is the same pattern used by `SkillTool` (which takes `self._agent`).

### BackgroundTaskManager

Shared state object for background processes:

```python
@dataclass
class BackgroundTask:
    task_id: str
    process: asyncio.subprocess.Process
    command: str
    stdout_buffer: deque[str]  # max ~1MB
    stderr_buffer: deque[str]
    started_at: float

class BackgroundTaskManager:
    tasks: dict[str, BackgroundTask]
    async def start(self, command, ...) -> str: ...
    async def read(self, task_id, lines) -> str: ...
    async def stop(self, task_id, signal) -> str: ...
    def list(self) -> str: ...
```

### Callback for AskUserQuestion

The TUI layer provides an async callback:

```python
async def on_user_question(questions: list[dict]) -> list[dict]:
    # Render UI, wait for user input, return answers
    ...
```

In headless/REPL mode, the callback prints the question and reads from stdin.

## Collaboration Mode Tool Matrix

| Tool | BUILD | PLAN |
|------|-------|------|
| Agent | Yes | No |
| AskUserQuestion | Yes | Yes |
| Bash (background) | Yes | No |
| Monitor | Yes | Yes (read-only) |
| EnterPlanMode | Yes | No |
| ExitPlanMode | Yes | Yes |

## File Changes Summary

| File | Change |
|------|--------|
| `codeflow/tools/agent_tool.py` | New: AgentTool |
| `codeflow/tools/question.py` | New: AskUserQuestionTool |
| `codeflow/tools/monitor.py` | New: MonitorTool + BackgroundTaskManager |
| `codeflow/tools/plan_mode.py` | New: EnterPlanModeTool + ExitPlanModeTool |
| `codeflow/tools/shell.py` | Extend BashTool with `run_in_background` |
| `codeflow/bootstrap.py` | Register 5 new tools, create BackgroundTaskManager |
| `codeflow/agent/core.py` | Add `on_user_question` callback, `set_collaboration_mode()` |
| `codeflow/collaboration.py` | Update PLAN_MODE_ALLOWED_TOOLS |
