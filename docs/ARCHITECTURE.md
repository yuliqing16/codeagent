# Architecture

## Overview
CodeFlow is a modular Python application built with Textual for the TUI. It follows a layered architecture designed for extensibility and maintainability, enabling AI-assisted coding through OpenAI-compatible APIs.

## Directory Structure

```
codeflow/
├── __init__.py
├── __main__.py           # Main entry point for `python3 -m codeflow`
├── headless.py           # Headless mode entry point
│
├── agent/                # Core agent logic
│   ├── context.py        # Context management
│   ├── core.py           # Main Agent class
│   ├── history.py        # Session history persistence
│   ├── prompt_builder.py # Composable system prompt sections
│   ├── subagent.py       # Parallel subagent execution
│   └── tool_execution.py # Shared tool argument parsing, timeout, and callbacks
│
├── config/               # Configuration management
│   ├── paths.py          # Path constants
│   └── settings.py       # Settings loading/validation
│
├── model/                # API client layer
│   └── client.py         # OpenAI-compatible API client
│
├── skills/               # Plugin system
│   ├── base.py           # Skill base classes
│   ├── loader.py         # Skill loading/discovery
│
├── tools/                # Tool layer
│   ├── base.py           # Tool base classes
│   ├── file_ops.py       # Read, Write, Edit, MultiEdit, Diff, PatchApply
│   ├── registry.py       # Tool registry
│   ├── shell.py          # Bash shell execution
│   ├── search.py         # Search tools (ripgrep, ag)
│   ├── todo.py           # Todo management
│   ├── verify.py         # Verification command runner and status tracking
│   ├── repo_map.py       # Python AST symbol map
│   ├── format.py         # Lightweight source formatter
│   ├── monitor.py        # Background shell task control
│   ├── web.py            # Web fetching
│   ├── skills.py         # Skill invocation tool
│   └── agent_tool.py     # SubAgent invocation tool
│
├── eval/                 # Repeatable coding-agent eval runner
│   ├── __init__.py
│   └── runner.py         # JSON/JSONL task loading, execution, reports
│
├── tui/                  # Textual UI
│   ├── app.py            # Main TUI application
│   ├── screens/          # Screen definitions
│   │   ├── model_select.py
│   │   └── ...
│   └── widgets/          # Reusable widgets
│       ├── chat.py
│       ├── input.py
│       ├── preview.py
│       ├── progress.py
│       ├── tool_call.py
│       └── status_bar.py
│
└── commands/             # Slash command system
    ├── base.py           # Command base classes
    ├── builtin.py        # Built-in commands
    └── registry.py       # Command registry
```

## Core Modules

### agent/core.py
The main `Agent` class that orchestrates LLM interaction, tool execution, and context management. Handles the main conversation loop, Build/Plan tool exposure, same-turn tool scheduling, and verification status wiring.

### agent/context.py
Manages conversation context, including message history, loaded files, structured runtime facts, and token tracking. Automatically prunes old tool outputs and compresses context when needed.

### agent/prompt_builder.py
Builds the base system prompt from named sections such as identity, simple safety, tone, engineering workflow, tool policy, project instructions, skills, environment, and code-reference rules. Collaboration mode prompts remain transient overlays from `collaboration.py` so Build/Plan switching does not rewrite the base prompt.

### agent/history.py
`SessionManager` for persisting and restoring conversation sessions. Saves to `~/.codeflow/history/`, including tool-call metadata, summary state, and file metadata needed for semantic session restore.

### agent/subagent.py
`SubAgent` class for executing specialized subtasks in parallel. Supports concurrent execution with configurable limits. SubAgents launched through the `Agent` tool default to read-only tools unless write/process access is explicitly requested. Each SubAgent gets an isolated `ContextManager` seeded with stable project docs and system overlays; deeper `AGENTS.md` or `CLAUDE.md` files discovered by SubAgent tool use are loaded into the child context, not the parent conversation.

### agent/tool_execution.py
Shared tool-call helper used by Agent and SubAgent. It aggregates streamed tool-call chunks, parses JSON arguments, applies allow-list checks, enforces tool/default timeouts, and emits consistent start/end callbacks.

### model/client.py
`LLMClient` providing a unified interface to OpenAI-compatible APIs. Handles authentication, retries, buffered streaming retries, and indexed tool-call fragment parsing.

### tools/registry.py
`ToolRegistry` for discovering, registering, and executing tools. Tools are discovered via entry points or explicit registration.

### tools/verify.py
`VerifyTool` runs a supplied or auto-discovered verification command and records the latest `VerificationStatus`. Common auto-discovery covers pytest, npm, cargo, and go projects.

### tools/file_ops.py
File tools accept absolute paths or workspace-relative paths and keep access inside the workspace by default. The default `tools.security_level: simple` allows direct writes/edits while retaining session snapshots for `Diff` / `RevertOwnChanges`; `strict` restores read-before-write/edit and mtime guards. `Read` is binary-safe and `MultiEdit` remains atomic.

### eval/runner.py
Minimal repeatable eval harness. Loads JSON/JSONL task files, runs each prompt through an agent factory, verifies each task with `VerifyTool`, and emits text/Markdown reports.

### skills/loader.py
`SkillLoader` that discovers SKILL.md-configured skills from `~/.codeflow/skills/`, `~/.agent/skills/`, and `./.codeflow/skills/`. Supports keyword and manual triggers.

### tui/app.py
The main `CodeFlowApp` class extending `textual.app.App`. Manages layout, screens, and the reactive UI state.

### tui/widgets/sidebar.py
Builds the tabbed Agent Sidebar state from context, model settings, stats, skills, running tools, file snapshots, and verification status. The UI keeps the preview in `Files`, operational telemetry in `Activity`, and verification/session health in `Overview`.

### commands/registry.py
`CommandRegistry` for slash command discovery and execution. Commands can be registered via decorators or entry points.

## Entry Points

- `python3 -m codeflow` → `codeflow.__main__:main()` - Launches TUI
- `codeflow` CLI script (if installed) - Same as above
- Headless: `codeflow/headless.py` - For programmatic execution

## Data Flow

1. **User Input** (TUI, REPL, or headless command line) → `Agent.process()`
2. **Context Preparation** → `Context.add_message()`, token counting
3. **LLM Call** → `LLMClient.chat_completion()` with tools
4. **Tool Execution** (if requested) → `Agent._execute_tool_batch()` → `run_tool()`
5. **Response Handling** → Format and display results
6. **History Update** → `SessionManager` persists messages, tool-call links, summaries, and file context metadata

All three entry points load applicable project docs such as `AGENTS.md` and `CLAUDE.md` into the permanent project-docs layer before user interaction begins. File, search, and shell tools can load deeper project docs for paths they access during the session. `.codeflow/SYSTEM.md` can replace the default system prompt, and `.codeflow/APPEND_SYSTEM.md` can append project-specific system rules.

Tool execution uses the tool metadata declared on `BaseTool`:
- `read_only` tools can run concurrently within the same model-requested batch.
- `mutates_files` and `runs_process` tools are serialized in model order so file and process side effects remain predictable.
- `default_timeout_ms` on a tool overrides the runtime default; otherwise `tools.default_timeout_ms` is used.
- Results are still appended to context in the original tool-call order so provider `tool_call_id` associations remain valid.

The TUI receives `on_tool_start` / `on_tool_end` callbacks and groups consecutive tool calls into one collapsible chat event. Expanding the group reveals the compact per-tool rows; completed tool rows can still be expanded for full output, while the sidebar stores target/result previews for recent tools.

Verification data flow:
1. `VerifyTool` executes a command or discovers one from project files.
2. It updates the shared `VerificationStatus`.
3. Status bar and Agent Sidebar render the latest status/command.
4. `Agent._record_tool_fact()` also records a compact verification fact in context.

Eval data flow:
1. `/eval` loads tasks with `load_eval_tasks()`.
2. `run_eval_tasks()` runs `agent.run_task(prompt)` for each task.
3. Each task is checked with `VerifyTool` in the task workdir.
4. `format_eval_report()` summarizes pass/fail counts and per-task status; `--report` writes the same report to disk.

For SubAgents:
1. Parent Agent delegates via the synchronous `Agent` tool, skill `as_subagent`, Markdown command `subagent: true`, or background `spawn_agent` / `wait_agents` tools
2. SubAgent runs its own LLM loop with restricted tools and isolated context; file-mutating and process-running tools are excluded unless explicitly allowed
3. Safe read-only synchronous `Agent` calls from the same parent turn can run concurrently; background SubAgents remain visible as SubAgent cards until collected; write-enabled or otherwise unsafe calls stay serialized by the shared tool execution policy
4. Results return to the parent as a bridge summary/tool result rather than importing the child conversation history wholesale

For Skills:
1. Input triggers skill (keyword match or manual)
2. Skill runs with specialized prompt and tool constraints
3. Skill output integrated into conversation

## Dependencies

### Production
- **textual** >=0.50.0 - TUI framework
- **httpx** >=0.27.0 - Async HTTP client
- **pyyaml** >=6.0 - Configuration parsing
- **rich** >=13.0 - Terminal formatting
- **pydantic** >=2.0 - Data validation
- **tiktoken** >=0.5.0 - Token counting

### Development
- **pytest**, **pytest-asyncio** - Testing
- **pytest-httpx** - HTTP mocking
- **pytest-textual-snapshot** - UI snapshot tests
- **pytest-timeout** - Test timeout protection
