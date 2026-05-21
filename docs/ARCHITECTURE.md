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
│   └── subagent.py       # Parallel subagent execution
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
│   ├── file_ops.py       # file_read, file_write
│   ├── registry.py       # Tool registry
│   ├── shell.py          # shell_exec
│   ├── search.py         # Search tools (ripgrep, ag)
│   ├── todo.py           # Todo management
│   ├── web.py            # Web fetching
│   └── skills.py         # Skill invocation tool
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
The main `Agent` class that orchestrates LLM interaction, tool execution, and context management. Handles the main conversation loop and decision-making.

### agent/context.py
Manages conversation context, including message history, loaded files, and token tracking. Automatically compresses context when needed.

### agent/prompt_builder.py
Builds the base system prompt from named sections such as identity, safety, tone, engineering workflow, task management, skills, tool policy, project instructions, environment, and code-reference rules. Collaboration mode prompts remain transient overlays from `collaboration.py` so Build/Plan switching does not rewrite the base prompt.

### agent/history.py
`SessionManager` for persisting and restoring conversation sessions. Saves to `~/.codeflow/history/`, including tool-call metadata, summary state, and file metadata needed for semantic session restore.

### agent/subagent.py
`SubAgent` class for executing specialized subtasks in parallel. Supports concurrent execution with configurable limits.

### model/client.py
`LLMClient` providing a unified interface to OpenAI-compatible APIs. Handles authentication, retries, buffered streaming retries, and indexed tool-call fragment parsing.

### tools/registry.py
`ToolRegistry` for discovering, registering, and executing tools. Tools are discovered via entry points or explicit registration.

### skills/loader.py
`SkillLoader` that discovers SKILL.md-configured skills from `~/.codeflow/skills/`, `~/.agent/skills/`, and `./.codeflow/skills/`. Supports keyword and manual triggers.

### tui/app.py
The main `CodeFlowApp` class extending `textual.app.App`. Manages layout, screens, and the reactive UI state.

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
4. **Tool Execution** (if requested) → `ToolRegistry.execute()`
5. **Response Handling** → Format and display results
6. **History Update** → `SessionManager` persists messages, tool-call links, summaries, and file context metadata

All three entry points load applicable project docs such as `AGENTS.md` into the permanent project-docs layer before user interaction begins. File, search, and shell tools can load deeper `AGENTS.md` files for paths they access during the session.

For SubAgents:
1. Parent Agent delegates to `SubAgent.execute()`
2. SubAgent runs its own LLM loop with restricted tools/context
3. Results returned to parent as tool call result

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
