# SubAgent Architecture v2 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace the current flat SubAgent/SubAgentManager with a Codex-style multi-agent system featuring AgentRegistry, AgentRole (TOML), ForkContext, inter-agent communication, and asyncio Task parallelism.

**Architecture:** New `codeflow/agent/subagent/` package with 11 modules. Each subagent runs as an isolated asyncio Task managed by AgentRegistry. AgentRoleLoader loads Codex-compatible `.codeflow/agents/*.toml` files. SpawnTree persists parent-child edges. CompletionWatcher notifies parents. MessageChannel handles inter-agent messaging.

**Tech Stack:** Python 3.12+, asyncio, dataclasses, tomllib (stdlib), tiktoken

---

## New Files

```
codeflow/agent/subagent/__init__.py     # Public API re-exports
codeflow/agent/subagent/types.py        # All data types
codeflow/agent/subagent/lifecycle.py    # Status transitions
codeflow/agent/subagent/spawn_tree.py   # Parent-child edges, persistence
codeflow/agent/subagent/context.py      # ForkContext helpers
codeflow/agent/subagent/role.py         # TOML loader, config merge
codeflow/agent/subagent/channel.py      # MessageChannel (async queues)
codeflow/agent/subagent/watcher.py      # CompletionWatcher
codeflow/agent/subagent/registry.py     # AgentRegistry
codeflow/agent/subagent/thread.py       # SubAgentThread (asyncio Task)
codeflow/agent/subagent/manager.py      # SubAgentSystem facade
codeflow/agent/subagent/tools.py        # Model-facing tool schemas

tests/agent/subagent/__init__.py
tests/agent/subagent/test_types.py
tests/agent/subagent/test_lifecycle.py
tests/agent/subagent/test_spawn_tree.py
tests/agent/subagent/test_context.py
tests/agent/subagent/test_role.py
tests/agent/subagent/test_channel.py
tests/agent/subagent/test_watcher.py
tests/agent/subagent/test_registry.py
tests/agent/subagent/test_thread.py
tests/agent/subagent/test_manager.py
tests/agent/subagent/test_tools.py
```

## Modified Files

```
codeflow/agent/__init__.py              # Update exports
codeflow/agent/core.py                  # Rewrite subagent methods
codeflow/tools/agent_tool.py            # Use SubAgentSystem
codeflow/tui/widgets/subagent.py        # Enhance widget
codeflow/tui/app.py                     # Update callbacks
codeflow/bootstrap.py                   # Replace SubAgentManager
codeflow/config/settings.py             # Extend SubAgentSettings
```

## Deleted Files

```
codeflow/agent/subagent.py              # Replaced by package
tests/agent/test_subagent.py            # Replaced by new tests
```

---
### Task 1: Create subagent package + types.py

**Files:** `codeflow/agent/subagent/__init__.py`, `codeflow/agent/subagent/types.py`, `tests/agent/subagent/__init__.py`, `tests/agent/subagent/test_types.py`

- [ ] **Step 1: Write types.py with AgentStatus enum, AgentRoleConfig, SubAgentTaskHandle, SubAgentResult, SubAgentEvent, InterAgentMessage dataclasses**

See spec section 1 for exact fields.

- [ ] **Step 2: Write test_types.py** — test all dataclass defaults, AgentStatus members, asyncio.Event signalling in SubAgentTaskHandle, InterAgentMessage trigger_turn default.

Run: `pytest tests/agent/subagent/test_types.py -v`
Expected: PASS

- [ ] **Step 3: Write __init__.py** — re-export all types, lifecycle functions, role loader, registry, thread, manager, and tool schemas.

- [ ] **Step 4: Commit:** `git commit -m "feat: add subagent v2 types and package init"`

---

### Task 2: lifecycle.py

**Files:** `codeflow/agent/subagent/lifecycle.py`, `tests/agent/subagent/test_lifecycle.py`

```python
# Transition map:
# PENDING -> {INITIALIZING}
# INITIALIZING -> {RUNNING, ERRORED}
# RUNNING -> {COMPLETED, ERRORED, CANCELLED, TIMED_OUT, WAITING}
# WAITING -> {RUNNING, COMPLETED, ERRORED}
# Terminal: COMPLETED, ERRORED, CANCELLED, TIMED_OUT

def is_terminal(status): return status in _TERMINAL
def validate_transition(current, next): return next in _TRANSITIONS.get(current, set()) and not is_terminal(current)
```

- [ ] **Step 1: Implement lifecycle.py**
- [ ] **Step 2: Write test_lifecycle.py** — test is_terminal for all states, valid/invalid transitions, terminal states block all transitions.

Run: `pytest tests/agent/subagent/test_lifecycle.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent lifecycle transitions"`

---

### Task 3: spawn_tree.py

**Files:** `codeflow/agent/subagent/spawn_tree.py`, `tests/agent/subagent/test_spawn_tree.py`

```python
class SpawnTree:
    add_edge(parent_id: str|None, child_id: str)
    remove_node(node_id: str)  # cascading
    parent_of(node_id) -> str|None
    children_of(node_id) -> set[str]
    depth(node_id) -> int
    all_descendants(node_id) -> set[str]
    to_dict() -> dict[str, str|None]
    from_dict(cls, data) -> SpawnTree
```

- [ ] **Step 1: Implement spawn_tree.py**
- [ ] **Step 2: Write test_spawn_tree.py** — test add/get children, parent_of, depth computation, cascading remove_node, to/from dict roundtrip, all_descendants.

Run: `pytest tests/agent/subagent/test_spawn_tree.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent spawn tree"`

---

### Task 4: context.py (ForkContext)

**Files:** `codeflow/agent/subagent/context.py`, `tests/agent/subagent/test_context.py`

```python
class ForkContext:
    @staticmethod
    def from_parent_messages(messages, fork_turns=None) -> list[Message]:
        # None -> isolated (empty)
        # 0 -> all filtered turns
        # N -> last N filtered turns
        # Filter: drop tool role msgs, drop assistant msgs with tool_calls, strip reasoning_content
```

- [ ] **Step 1: Implement context.py**
- [ ] **Step 2: Write test_context.py** — test isolated (None), fork_all (0), fork_last_N, filters tool_calls/reasoning/tool_role msgs.

Run: `pytest tests/agent/subagent/test_context.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent fork context"`

---

### Task 5: channel.py (MessageChannel)

**Files:** `codeflow/agent/subagent/channel.py`, `tests/agent/subagent/test_channel.py`

```python
class MessageChannel:
    ensure_queue(agent_id)
    async send(msg: InterAgentMessage)
    async receive(agent_id) -> InterAgentMessage|None
    async drain(agent_id) -> list[InterAgentMessage]
    cleanup(agent_id)
```

- [ ] **Step 1: Implement channel.py** using `asyncio.Queue` per agent
- [ ] **Step 2: Write test_channel.py** — test send/receive, receive returns None when empty, drain returns all, cleanup removes queue.

Run: `pytest tests/agent/subagent/test_channel.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent message channel"`

---

### Task 6: watcher.py (CompletionWatcher)

**Files:** `codeflow/agent/subagent/watcher.py`, `tests/agent/subagent/test_watcher.py`

```python
class CompletionWatcher:
    def __init__(self, channel, registry)
    async def watch(self, thread, parent_id):
        await thread.wait_until_terminal()
        await channel.send(InterAgentMessage(source=thread.task_id, target=parent_id, content=thread.build_bridge_summary(), trigger_turn=True))
```

- [ ] **Step 1: Implement watcher.py**
- [ ] **Step 2: Write test_watcher.py** — mock thread with wait_until_terminal, verify completion message sent to channel.

Run: `pytest tests/agent/subagent/test_watcher.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent completion watcher"`

---

### Task 7: role.py (AgentRoleLoader + TOML parsing)

**Files:** `codeflow/agent/subagent/role.py`, `tests/agent/subagent/test_role.py`

```python
BUILTIN_ROLES = {"general-purpose", "explore", "plan"}  # AgentRoleConfig dict

class AgentRoleLoader:
    def __init__(self, global_agents_dir=None, project_agents_dir=None)
    def resolve(agent_type, model_client=None) -> AgentRoleConfig:
        # 1. Start with builtin role, fallback to general-purpose
        # 2. Override from global TOML if exists
        # 3. Override from project TOML if exists
        # 4. If model specified and not found in client, set model=None (fallback to parent)
    def list_names() -> list[str]
    def _parse_toml(path) -> AgentRoleConfig|None
```

TOML format: `[developer] instructions`, `[agent] model/tools/allow_writes/max_turns/timeout/fork_turns`, `[display] nickname`.

- [ ] **Step 1: Implement role.py** with builtin roles, TOML parser, config merge.
- [ ] **Step 2: Write test_role.py** — test builtins exist, resolve builtin/unknown, TOML loading with all fields, project overrides global, TOML overrides builtin, list_names includes TOML agents.

Run: `pytest tests/agent/subagent/test_role.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent role loader with TOML support"`

---

### Task 8: registry.py (AgentRegistry)

**Files:** `codeflow/agent/subagent/registry.py`, `tests/agent/subagent/test_registry.py`

```python
class AgentRegistry:
    def __init__(self, max_threads=6, max_depth=1)
    async reserve(parent_id, agent_type) -> str  # depth/thread checks, semaphore, UUID
    async register(task_id, thread)
    async unregister(task_id)  # signal completion, cascade subtree, release semaphore
    async cancel_subtree(task_id)  # cancel thread + unregister
    async wait_completion(task_id, timeout) -> AgentStatus
    get_handle(task_id) -> SubAgentTaskHandle
    list_active() -> list[SubAgentTaskHandle]
```

Uses `asyncio.Semaphore`, `asyncio.Event` per task_id, and `SpawnTree`.

- [ ] **Step 1: Implement registry.py**
- [ ] **Step 2: Write test_registry.py** — test reserve returns UUID, thread limit, depth limit, unregister releases slot, cancel_subtree cascades, wait_completion with timeout, get_handle, list_active.

Run: `pytest tests/agent/subagent/test_registry.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent registry"`

---

### Task 9: thread.py (SubAgentThread)

**Files:** `codeflow/agent/subagent/thread.py`, `tests/agent/subagent/test_thread.py`

```python
class SubAgentThread:
    def __init__(self, task_id, model_client, tool_registry, config: AgentRoleConfig, context, on_event=None)
    status: AgentStatus
    cancel()
    async wait_until_terminal()
    async run(input_text) -> SubAgentResult  # asyncio.wait_for around _run_internal
    def build_bridge_summary() -> str

    # Internal: model->tool loop (max config.max_turns), cancellation checks,
    # streaming with chunk aggregation, tool execution via shared helpers
```

Reuses `run_tool_batch` from `agent/tool_execution.py`.

- [ ] **Step 1: Implement thread.py** — mirror current SubAgent logic but use AgentRoleConfig, AgentStatus enum, SubAgentResult dataclass.
- [ ] **Step 2: Write test_thread.py** — test basic execution, status transitions, cancel, events, max_turns, bridge_summary, wait_until_terminal, timeout.

Run: `pytest tests/agent/subagent/test_thread.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent thread execution"`

---

### Task 10: manager.py (SubAgentSystem facade)

**Files:** `codeflow/agent/subagent/manager.py`, `tests/agent/subagent/test_manager.py`

```python
class SubAgentSystem:
    def __init__(self, model_client, role_loader, max_threads=6, max_depth=1,
                 on_event=None, create_subagent_context=None,
                 create_subagent_tool_registry=None, parent_messages=None)
    async spawn(message, agent_type, **overrides) -> SubAgentTaskHandle
    async wait_completion(task_id, timeout=300) -> SubAgentResult
    async send_message(task_id, content, trigger_turn=False)
    async close_agent(task_id)
    list_agents() -> list[SubAgentTaskHandle]
    async cancel_all()
```

- [ ] **Step 1: Implement manager.py** — integrates Registry/Thread/Role/Channel/Watcher/ForkContext.
- [ ] **Step 2: Write test_manager.py** — test spawn+wait_completion lifecycle, list_agents, cancel_all, send_message.

Run: `pytest tests/agent/subagent/test_manager.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent system manager facade"`

---

### Task 11: tools.py (model-facing schemas)

**Files:** `codeflow/agent/subagent/tools.py`, `tests/agent/subagent/test_tools.py`

```python
SUBAGENT_TOOL_SCHEMAS = [
    spawn_agent(message, agent_type?, model?, fork_turns?),
    wait_agents(targets[], timeout?),
    send_message(target, content),
    followup_task(target, content),
    close_agent(target),
    list_agents(),
]
```

- [ ] **Step 1: Implement tools.py** — OpenAI-compatible function tool spec dicts.
- [ ] **Step 2: Write test_tools.py** — test all 6 schemas exist, required params, agent_type optional.

Run: `pytest tests/agent/subagent/test_tools.py -v`
Expected: PASS

- [ ] **Step 3: Commit:** `git commit -m "feat: add subagent model-facing tool schemas"`

---

### Task 12: Update settings.py

**Files:** `codeflow/config/settings.py`

```python
class SubAgentSettings(BaseModel):
    max_threads: int = 6   # was max_concurrent=3
    max_depth: int = 1     # new
    default_timeout: int = 300
```

- [ ] **Step 1:** Change `SubAgentSettings` model, update `DEFAULT_CONFIG` string.
- [ ] **Step 2:** Run `pytest tests/config/test_settings.py -v`. Fix any failures.
- [ ] **Step 3:** Commit: `git commit -m "feat: extend SubAgentSettings with max_threads/max_depth"`

---

### Task 13: Rewrite agent_tool.py

**Files:** `codeflow/tools/agent_tool.py`

- [ ] **Step 1:** Rewrite `AgentTool.__init__` to accept `subagent_system` instead of `agent`.
- [ ] **Step 2:** Rewrite `execute()` to call `subagent_system.spawn()` + `subagent_system.wait_completion()`.
- [ ] **Step 3:** Simplify `is_parallel_safe()` — return `not allow_writes`.
- [ ] **Step 4:** Update `tests/tools/test_agent_tool.py` for new interface (mock SubAgentSystem).
- [ ] **Step 5:** Commit: `git commit -m "refactor: rewrite AgentTool to use SubAgentSystem"`

---

### Task 14: Rewrite agent/core.py subagent methods

**Files:** `codeflow/agent/core.py`

- [ ] **Step 1:** Replace imports: `from codeflow.agent.subagent import SubAgentSystem, AgentRoleLoader, ...`
- [ ] **Step 2:** Add `self.subagent_system` attribute (initialized in bootstrap).
- [ ] **Step 3:** Add `initialize_subagent_system(cwd)` — creates SubAgentSystem with project/global agent dirs.
- [ ] **Step 4:** Rewrite `run_subagent_task()` to delegate to `self.subagent_system.spawn()` + `wait_completion()`.
- [ ] **Step 5:** Rewrite `run_command_subagent()` similarly.
- [ ] **Step 6:** Rewrite `execute_skill()` subagent path similarly.
- [ ] **Step 7:** Run `pytest tests/agent/test_core.py -v`. Fix failures.
- [ ] **Step 8:** Commit: `git commit -m "refactor: integrate SubAgentSystem into Agent core"`

---

### Task 15: Update bootstrap.py

**Files:** `codeflow/bootstrap.py`

- [ ] **Step 1:** Import `SubAgentSystem, AgentRoleLoader` from `codeflow.agent.subagent`.
- [ ] **Step 2:** In `build_runtime()`, after creating agent:
  - Resolve the project config dir for `.codeflow/agents/` and the global `~/.codeflow/agents/`.
  - Create `AgentRoleLoader(global_agents_dir, project_agents_dir)`.
  - Create `SubAgentSystem(model_client, role_loader, ...)` and assign to `agent.subagent_system`.
- [ ] **Step 3:** Change `tools.register(AgentTool(agent))` to `tools.register(AgentTool(agent.subagent_system))`.
- [ ] **Step 4:** Run `pytest tests/test_bootstrap.py -v`. Fix failures.
- [ ] **Step 5:** Commit: `git commit -m "refactor: wire SubAgentSystem into bootstrap"`

---

### Task 16: Delete old code + update imports

**Files:** Delete `codeflow/agent/subagent.py`

- [ ] **Step 1:** Update `codeflow/agent/__init__.py` to import from `codeflow.agent.subagent` package instead of old module.
- [ ] **Step 2:** Search remaining imports: `rg "from codeflow.agent.subagent import|from codeflow\.agent import.*SubAgent"` and update all to new package.
- [ ] **Step 3:** Delete `codeflow/agent/subagent.py`.
- [ ] **Step 4:** Update TUI widget, app.py, repl.py, headless.py references.
- [ ] **Step 5:** Run full test suite: `pytest tests/ -v --ignore=tests/agent/test_subagent.py`
- [ ] **Step 6:** Commit: `git commit -m "chore: remove old subagent.py, update all imports"`

---

### Task 17: Enhance TUI SubAgentWidget

**Files:** `codeflow/tui/widgets/subagent.py`, `tests/tui/test_subagent_widget.py`

- [ ] **Step 1:** Update to handle new `SubAgentEvent` format from `codeflow.agent.subagent.types`.
- [ ] **Step 2:** Add support for WAITING status display, new AgentStatus-based status colors.
- [ ] **Step 3:** Update `set_result()` to use `SubAgentResult` from new types module.
- [ ] **Step 4:** Run `pytest tests/tui/test_subagent_widget.py -v`. Fix failures.
- [ ] **Step 5:** Commit: `git commit -m "refactor: update SubAgentWidget for v2 types"`

---

### Task 18: Final integration + full test suite

- [ ] **Step 1:** Run `pytest tests/ -v --ignore=tests/agent/test_subagent.py` — all tests must pass.
- [ ] **Step 2:** Run `python3 -m codeflow` to verify TUI starts without import errors.
- [ ] **Step 3:** Test with a real model: spawn subagent via Agent tool, verify it works.
- [ ] **Step 4:** Create sample `.codeflow/agents/reviewer.toml` and verify it's loaded.
- [ ] **Step 5:** Commit: `git commit -m "test: verify full integration of subagent v2"`

---

## Task Order Dependency Graph

```
Task 1 (types) ──┬── Task 2 (lifecycle) ──────────────┐
                 ├── Task 3 (spawn_tree) ──────────────┤
                 ├── Task 4 (context) ─────────────────┤
                 ├── Task 5 (channel) ─────────────────┤
                 └── Task 6 (watcher) ──┐               │
                                        │               │
Task 7 (role) ──────────────────────────┤               │
                                        │               │
                   ┌────────────────────┘               │
                   ▼                                    │
              Task 8 (registry) ────────────────────────┤
                   │                                    │
                   ▼                                    │
              Task 9 (thread) ──────────────────────────┤
                   │                                    │
              Task 10 (manager) ────────────────────────┘
                   │
              Task 11 (tools)
                   │
                   ▼
              Task 12 (settings) ──> Task 13 (agent_tool) ──> Task 14 (core)
                   │                                                     │
                   └─────────────────────────────────────────────────────┤
                                                                         ▼
                                                                    Task 15 (bootstrap)
                                                                         │
                                                                         ▼
                                                                    Task 16 (delete old)
                                                                         │
                                                                         ▼
                                                                    Task 17 (TUI widget)
                                                                         │
                                                                         ▼
                                                                    Task 18 (integration)
```

Tasks 2-6 are independent and can be implemented in parallel.
Tasks 12 is independent of 2-11 and can run in parallel with them.
Tasks 1-11 are the pure new code (no modifications to existing code).
Tasks 12-17 are integration/modification of existing code.
Task 18 is final verification.
