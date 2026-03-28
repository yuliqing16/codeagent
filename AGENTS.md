# CodeFlow Project Context

## Overview
- **Name**: codeflow
- **Type**: Python (Textual TUI)
- **Version**: 0.1.0
- **Description**: A Python TUI Code Agent that provides an interactive terminal interface for AI-assisted coding with OpenAI-compatible APIs.

## Quick Start

- **Install**: `pip install -e .` (or `pip install -e ".[dev]"` for development dependencies)
- **Dev**: `python -m codeflow` or `./run.sh`
- **Test**: `pytest tests/ -v` or `./test.sh` (full suite with reports)
- **Lint**: *(no linter configured yet; consider adding ruff or black)*

## Architecture

CodeFlow is a modular Python application built with Textual for the TUI. It follows a layered architecture:

- **model**: API client for OpenAI-compatible services
- **agent**: Core agent logic, context management, subagent execution
- **tools**: File operations, shell execution, search, web fetch, todo management
- **skills**: Plugin system (YAML-driven skills, builtin skills like code-review, brainstorming)
- **tui**: Textual UI components, screens, widgets
- **commands**: Slash command system

Current TUI layout is chat-first:
- **left**: main conversation stage
- **right**: preview/context sidebar on wide screens
- **bottom**: compact tray-style input area with inline status, command completion, terminal-style mode prefixes (`>`, `/`, `!`), independent `Build` / `Plan` collaboration mode hinting, and per-mode up/down input history navigation
- **narrow screens**: automatically hide the right sidebar to avoid crowding

Current collaboration behavior:
- **Build**: default execution-oriented mode
- **Plan**: planning-oriented mode that keeps `prompt` / `command` / `shell` available, but restricts agent tool exposure and renders plan/decision cards in chat
- **shortcut**: `Shift+Tab` toggles `Build` / `Plan`
- **plan UI**: latest plan replaces the previous visible plan card; decision cards support `↑` / `↓` / `Enter` and custom input via the final option

Entry point: `codeflow/__main__.py`

## Documentation

- [Commands](docs/COMMANDS.md) - Detailed command reference and workflows
- [Architecture](docs/ARCHITECTURE.md) - In-depth architecture and data flow
- [Style Guide](docs/STYLE.md) - Coding conventions and standards

## AI Agent Instructions

- **TDD Required**: Always write tests before implementing features. Run `pytest tests/ -v` after changes.
- **Testing**: Cover all new code with unit and integration tests. Include edge cases (nulls, empty arrays, errors).
- **Verification**: Ensure the app starts (`python -m codeflow`) and works correctly.
- **Dependencies**: Modify `pyproject.toml` for dependencies; never install manually.
- **Documentation**: Update README.md and AGENTS.md when UI features change.
- **Code Style**: Follow PEP 8, use type hints, `snake_case` for functions/variables, `PascalCase` for classes.
- **Async**: Use `async/await` properly; test async code with `pytest-asyncio`.

*Last updated: 2026-03-28*
