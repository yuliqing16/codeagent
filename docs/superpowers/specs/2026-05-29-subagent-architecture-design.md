# SubAgent Architecture v2 — Design Document

## Overview

Completely overhaul the subagent system to match Codex's architecture, replacing the current simple `SubAgentManager` with a full-featured multi-agent runtime supporting custom agent definitions, fork context, inter-agent communication, and persistent spawn tree.

### Goals

- Full compatibility with Codex community `.codex/agents/*.toml` format
- True async parallel execution (asyncio Task per subagent)
- Optionally fork parent conversation context
- Inter-agent messaging and wait patterns
- Persistent agent spawn tree for session recovery
- Agent lifecycle with rich status tracking

### Non-Goals

- CSV batch processing (future)
- Path-based agent resolution (future — use flat IDs for now)
- Subprocess-level isolation (use asyncio Tasks, not multiprocessing)

---

## Architecture

### Module Layout

```
codeflow/agent/subagent/
├── __init__.py
├── types.py          # AgentStatus, AgentPath, AgentRoleConfig, SubAgentEvent, SubAgentResult, InterAgentMessage
├── lifecycle.py      # Agent status transitions: pending → initializing → running → completed/errored/cancelled/timed_out, WAITING for sub-subagents
├── registry.py       # AgentRegistry: slot reservation, depth/thread limits, completion events, cancel propagation
├── thread.py         # SubAgentThread: wraps Context+Model loop in isolated asyncio Task
├── role.py           # AgentRoleLoader: loads .codeflow/agents/*.toml, config layering merge, model fallback
├── spawn_tree.py     # SpawnTree: parent-child edges, persist to SessionManager JSON
├── context.py        # ForkContext: snapshot parent messages, filter tool calls, inject structured context
├── watcher.py        # CompletionWatcher: background monitor, notify parent on completion
├── channel.py        # MessageChannel: per-agent async queues for inter-agent communication
├── manager.py        # SubAgentSystem: top-level facade (spawn/wait/send/close/list)
└── tools.py          # Model-facing tool schemas: spawn_agent, wait_agents, send_message, close_agent, list_agents, followup_task
```

### Data Flow

```
Model tool call (spawn_agent)
  → agent_tool.py handler
    → SubAgentSystem.spawn()
      → registry.reserve_slot(parent_id, agent_type)  # depth/thread check
      → role.resolve(agent_type)                       # TOML config + merge
      → context.fork(parent_messages, fork_turns)      # optional fork
      → SubAgentThread(config, context, tools)
      → spawn_tree.add_edge(parent_id, child_id)
      → watcher.watch(thread)                          # background completion notify
      → return SubAgentTaskHandle(task_id)
```

---

## Component Details

### 1. types.py — Core Data Types

```python
class AgentStatus(Enum):
    PENDING = "pending"
    INITIALIZING = "initializing"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    ERRORED = "errored"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"

@dataclass
class AgentRoleConfig:
    name: str
    description: str
    instructions: str
    model: str | None = None           # None = inherit parent
    tools: list[str] | None = None     # None = read-only default set
    allow_writes: bool = False
    max_turns: int = 3
    timeout: float = 300.0
    fork_turns: int | None = None      # None = isolated, 0 = all, N = last N
    nickname: str | None = None

@dataclass
class SubAgentTaskHandle:
    task_id: str
    path: str                          # simple: "root/task_1"
    status: AgentStatus
    event: asyncio.Event               # signals when status reaches terminal

@dataclass
class SubAgentResult:
    task_id: str
    content: str
    success: bool
    error: str | None
    tool_calls_count: int
    turns_used: int
    files_read: list[str]
    files_changed: list[str]

@dataclass
class SubAgentEvent:
    task_id: str
    event_type: str                    # started/turn/tool_start/tool_end/streaming/completed/error/timeout/cancelled
    data: dict[str, Any] | None

@dataclass
class InterAgentMessage:
    source_id: str
    target_id: str
    content: str
    trigger_turn: bool = False
```

### 2. lifecycle.py — Status Transitions

```
PENDING ─▶ INITIALIZING ─▶ RUNNING ─▶ COMPLETED
                     │          │
                     │          ├─▶ ERRORED
                     │          ├─▶ CANCELLED
                     │          └─▶ TIMED_OUT
                     │
                     └─▶ ERRORED (init failed)

RUNNING ─▶ WAITING (agent spawned sub-subagent)
WAITING ─▶ RUNNING (sub-subagent completed)
```

Terminal states (non-reversible): `COMPLETED`, `ERRORED`, `CANCELLED`, `TIMED_OUT`.

### 3. registry.py — AgentRegistry

```python
class AgentRegistry:
    _slots: dict[str, SubAgentThread]
    _semaphore: asyncio.Semaphore       # max_threads (default 6)
    _completed: dict[str, asyncio.Event]
    _tree: SpawnTree

    async def reserve(self, parent_id: str | None, agent_type: str) -> str:
        """Check depth/thread limits, allocate slot, return task_id"""
        # depth check: walk _tree ancestors, must not exceed max_depth (default 1)
        # thread check: len(_slots) < max_threads
        # await _semaphore.acquire()
        # task_id = uuid4_hex[:8]
        # _slots[task_id] = placeholder
        # _completed[task_id] = asyncio.Event()
        # _tree.add_edge(parent_id, task_id)
        return task_id

    async def register(self, task_id, thread):
        _slots[task_id] = thread

    async def unregister(self, task_id):
        """Set completion event, notify parent watcher, cancel subtree, release slot"""
        _completed[task_id].set()
        for child_id in _tree.children_of(task_id):
            await self.unregister(child_id)
        # cancel thread task, release semaphore, remove from tree

    async def cancel_subtree(self, task_id):
        """Cancel agent and all descendants"""

    async def wait_completion(self, task_id, timeout) -> AgentStatus:
        """Wait for agent to reach terminal state"""
```

Limits:
| Param | Default | Description |
|-------|---------|-------------|
| `max_threads` | 6 | Max concurrent alive agents |
| `max_depth` | 1 | Max nesting (root=0, children=1, grandchildren blocked) |
| `default_timeout` | 300s | Per-subagent default timeout |

### 4. thread.py — SubAgentThread

```python
class SubAgentThread:
    """Runs an isolated model→tool loop in its own asyncio Task."""
    task_id: str
    config: AgentRoleConfig
    context: ContextManager        # isolated, optionally forked
    tools: ToolRegistry             # filtered by role config
    model: OpenAIClient
    status: AgentStatus

    async def run(self) -> SubAgentResult:
        """Main loop: build messages → call model → execute tools → repeat"""
        # Per-turn: check timeout, check cancellation, check incoming messages
        # Max turns bounded by config.max_turns
        # On completion: emit COMPLETED with bridge summary
        # On error: emit ERRORED with error message

    def cancel(self):
        """Set cancellation flag for next turn check"""

    def build_bridge_summary(self) -> str:
        """Compact summary for parent: tool counts, files, result snippet"""
```

### 5. role.py — AgentRoleLoader

TOML format (Codex-compatible):

```toml
# .codeflow/agents/code-reviewer.toml
name = "code-reviewer"
description = "Use this agent when you need to review code for bugs, style, or security issues"

[developer]
instructions = """You are a code reviewer. Report findings as structured lists."""

[agent]
model = "claude-sonnet-4-20250514"
# tools = ["Read", "Grep", "Glob", "Diff", "LS"]
# allow_writes = false
# max_turns = 5
# timeout = 120
# fork_turns = 3

[display]
nickname = "reviewer"
```

Loading and merge order (highest to lowest):
1. Runtime overrides (spawn call params)
2. Agent TOML `[agent]` block
3. Parent agent snapshot config
4. Global settings defaults

Special rules:
- `provider`/`api_key`: always inherited from parent
- `tools`: if unspecified, default to read-only set (Read/Grep/Glob/LS/Diff)
- `allow_writes`: default `false`, must opt-in in TOML
- `model`: if specified model not found in endpoints, fallback to parent's model

Load paths:
```
./.codeflow/agents/*.toml     → project-level (overrides global)
~/.codeflow/agents/*.toml     → global-level (default)
built-in                       → general, explore, plan (can be overridden by same-named TOML)
```

### 6. context.py — ForkContext

```python
class ForkContext:
    @staticmethod
    def from_parent_messages(
        messages: list[Message],
        fork_turns: int | None = None,
    ) -> list[Message]:
        """Extract and filter parent messages for subagent context.
        fork_turns=None: isolated (empty)
        fork_turns=0: all turns
        fork_turns=N: last N turns
        """
```

Fork filter rules:
| Keep | Drop |
|------|------|
| `role: user` messages | `role: tool` results |
| `role: assistant` text-only messages | `role: assistant` `tool_calls` |
| Compressed summary messages | `reasoning_content` |

### 7. channel.py — MessageChannel

```python
class MessageChannel:
    _queues: dict[str, asyncio.Queue[InterAgentMessage]]

    async def send(self, msg: InterAgentMessage):
        await _queues[msg.target_id].put(msg)
        if msg.trigger_turn:
            await registry.interrupt(msg.target_id)

    async def receive(self, agent_id: str) -> InterAgentMessage | None:
        return await _queues[agent_id].get() if not _queues[agent_id].empty() else None

    async def drain(self, agent_id: str) -> list[InterAgentMessage]:
        """Returns all pending messages"""
```

### 8. watcher.py — CompletionWatcher

```python
class CompletionWatcher:
    async def watch(self, thread: SubAgentThread, parent_id: str):
        """Background task: wait for thread to reach terminal state,
        then send completion notification to parent's message channel."""
        await thread.wait_until_terminal()
        msg = InterAgentMessage(
            source_id=thread.task_id,
            target_id=parent_id,
            content=thread.build_bridge_summary(),
            trigger_turn=True
        )
        await channel.send(msg)
```

### 9. manager.py — SubAgentSystem

Top-level facade replacing current `SubAgentManager`.

```python
class SubAgentSystem:
    registry: AgentRegistry
    role_loader: AgentRoleLoader
    channel: MessageChannel

    async def spawn(self, message: str, agent_type: str, **overrides) -> SubAgentTaskHandle:
        """Spawn a new subagent"""

    async def wait_completion(self, task_id: str, timeout: float = 300) -> SubAgentResult:
        """Wait for agent to complete"""

    async def send_message(self, task_id: str, content: str, trigger_turn: bool = False):
        """Send message to existing agent"""

    async def close_agent(self, task_id: str):
        """Close agent and its subtree"""

    async def list_agents(self) -> list[SubAgentTaskHandle]:
        """List all active agents"""

    async def cancel_all(self):
        """Cancel all active agents"""
```

### 10. tools.py — Model-Facing Tool Schemas

```python
# Tools exposed to the model:
TOOLS = {
    "spawn_agent": {
        "description": "Spawn a subagent with the given task",
        "parameters": {
            "message": "...",       # required: task description
            "agent_type": "...",    # optional: agent type name (default "general-purpose")
            "model": "...",         # optional: model override
            "fork_turns": 0,        # optional: fork N turns from parent (null=isolated)
        }
    },
    "send_message": {
        "description": "Send message to an agent without triggering a turn",
        "parameters": {"target": "...", "content": "..."}
    },
    "followup_task": {
        "description": "Send message and trigger target agent to run a new turn",
        "parameters": {"target": "...", "content": "..."}
    },
    "wait_agents": {
        "description": "Wait for agents to reach terminal state",
        "parameters": {"targets": [...], "timeout": 300}
    },
    "close_agent": {
        "description": "Close an agent and its descendants",
        "parameters": {"target": "..."}
    },
    "list_agents": {
        "description": "List all currently alive agents with their status"
    },
}
```

---

## Integration with Existing Code

| Existing Module | Action |
|----------------|--------|
| `codeflow/agent/subagent.py` | **Delete**. Replaced by `subagent/` package. |
| `codeflow/agent/__init__.py` | Update exports to `subagent/`. |
| `codeflow/agent/core.py` | Rewrite `run_subagent_task()`, `run_command_subagent()`, `_create_subagent_context()` to use `SubAgentSystem`. |
| `codeflow/tools/agent_tool.py` | Rewrite to use `subagent/tools.py` schemas, delegate to `SubAgentSystem`. |
| `codeflow/tui/widgets/subagent.py` | Enhance to handle `SubAgentEvent` types, real-time status, inter-agent messages. |
| `codeflow/tui/widgets/progress.py` | Update to show subagent status from `SubAgentSystem.list_agents()`. |
| `codeflow/tui/app.py` | Update `_on_subagent_event()` callbacks. |
| `codeflow/bootstrap.py` | Replace `SubAgentManager` with `SubAgentSystem` in `build_runtime()`. |
| `codeflow/config/settings.py` | Add `SubAgentSystemSettings` (max_threads, max_depth, default_timeout). |
| `codeflow/commands/dynamic.py` | Adapt `as_subagent` frontmatter to `SubAgentSystem`. |
| `codeflow/agent/history.py` | Extend `SessionManager` with spawn tree persistence. |

## Unchanged Modules

- `codeflow/model/client.py`
- `codeflow/agent/context.py`
- `codeflow/tools/` (except `agent_tool.py`)
- `codeflow/skills/`

## Skills ↔ SubAgent Interop

Skills with `as_subagent: true` in their SKILL.md frontmatter run as subagents via `SubAgentSystem`. Users can also create `./.codeflow/agents/<skill-name>.toml` to customize a skill's subagent behavior (model, tools, timeout, fork_turns, etc.) without modifying the skill itself.

---

## Testing Strategy

- **Unit tests**: Each module in `subagent/` tested independently
  - `test_lifecycle.py`: status transitions, invalid transitions
  - `test_registry.py`: slot reservation, depth/thread limits, cancel propagation
  - `test_role.py`: TOML loading, config merge, model fallback, overlap resolution
  - `test_context.py`: fork filtering rules
  - `test_channel.py`: send/receive/drain with multiple agents
  - `test_watcher.py`: completion notification
- **Integration tests**: `test_manager.py`: spawn → run → complete → close lifecycle
- **TUI tests**: Widget rendering with mock events

---

## Key Design Decisions

1. **asyncio Tasks** not threads — matches project's async architecture, no GIL concerns
2. **Codex-compatible TOML format** — reuse community agent definitions
3. **Flat task IDs** not canonical paths — simpler, path-based resolution deferred
4. **Depth limit 1** — agents can spawn children but grandchildren are blocked
5. **Default read-only** — safety first, writes require explicit opt-in
6. **Model fallback** — if agent TOML specifies unavailable model, silently use parent's model