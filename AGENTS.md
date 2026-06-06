# CodeFlow Project Context

## Overview
- **Name**: codeflow
- **Type**: Python (Textual TUI)
- **Version**: 0.1.0
- **Description**: A Python TUI Code Agent that provides an interactive terminal interface for AI-assisted coding with OpenAI-compatible APIs.

## Quick Start

- **Install**: `pip install -e .` (or `pip install -e ".[dev]"` for development dependencies)
- **Dev**: `python3 -m codeflow` or `./run.sh`
- **Test**: `pytest tests/ -v` or `./test.sh` (full suite with reports)
- **Lint**: *(no linter configured yet; consider adding ruff or black)*

## Architecture

CodeFlow is a modular Python application built with Textual for the TUI. It follows a layered architecture:

- **model**: API client for OpenAI-compatible services; supports multiple configured endpoints, enabled-endpoint model aggregation, and both OpenAI Chat Completions and Responses protocols
- **agent**: Core agent logic, context management, subagent execution
- **tools**: File operations, shell execution, search, web fetch, todo management, verification, repository mapping, eval support
  - File tools: `Read` (token-budget-based with smart middle truncation, 10k default token budget replaces old 2000-line cap; preserves head/tail of large files; supports `token_budget`, `offset`, `limit` parameters; metadata header shows file path, line count, and token count), `ReadBatch` (reads multiple files in one call with shared token budget), `Write` (simple overwrite by default; strict mode restores read-before-write/mtime guards), `Edit` (unique-string replace), `MultiEdit` (atomic multi-edit), `LS`, `Diff`, `PatchApply`, `RevertOwnChanges`, `Format`
  - Search/context tools: `Glob`, `Grep`, `RepoMap`
  - Process tools: `Bash`, `Verify`; timeout values are in **milliseconds** where tool schemas expose `timeout`
  - Background task tool: `Monitor`
- **skills**: Plugin system (SKILL.md-driven skills loaded from `~/.codeflow/skills/`, `~/.agent/skills/`, `./.codeflow/skills/`)
- **tui**: Textual UI components, screens, widgets
- **commands**: Slash command system
  - Shared command metadata and execution live in `codeflow/commands/base.py`, `registry.py`, and `service.py`; TUI, REPL, and headless entrypoints should use `CommandService` rather than hand-rolling command behavior.
  - Built-ins are registered through `build_builtin_command_registry(cwd=..., agent=...)`, including aliases such as `/models`, `/endpoint`, `/compact`, `/ps`, and `/stop`.
  - Markdown commands load from `./.codeflow/commands/*.md` and `~/.codeflow/commands/*.md`; frontmatter can define `description`, `aliases`, `category`, `argument-hint`, `allowed-tools`, `mode`, `model`, `subagent`, and `allow-writes`.
  - Loaded skills are also exposed as direct slash commands when their names do not conflict with built-ins.

Current TUI layout is chat-first:
- **left**: main conversation stage
- **right**: tabbed Agent Sidebar on wide screens with `Overview` / `Files` / `Activity` / `Skills`; `Overview` shows context usage by layer, model/API status, collaboration mode, verification status, session health, and compression state; `Files` embeds the syntax-highlighted preview and file change status, with large preview/context sync bounded to the first 2000 lines for responsiveness; `Activity` shows API request count, input/output tokens, and cached input token hits
- **tool calls**: consecutive tool calls aggregate into one collapsible chat event showing count, names, running/error state, elapsed time, and result size; expanding the group reveals per-tool one-line events, and clicking a completed tool event expands/collapses its full result; synchronous `Agent` calls are labeled `Agent (sync subagent)` to distinguish them from background `spawn_agent` / `wait_agents` SubAgent cards; full results stay in context/session data, and `TodoWrite` also renders an `Updated Plan` todo card in chat
- **bottom**: compact tray-style input area with inline status, command completion, terminal-style mode prefixes (`>`, `/`, `!`), independent `Build` / `Plan` collaboration mode hinting, and per-mode up/down input history navigation
- **command completion**: command-name completion shows metadata from `CommandSpec`; argument completion handles models, skills, saved sessions, background tasks, and paths for file-oriented commands including `/mention`
- **focus**: main TUI keeps the bottom input focused by default and after routine interactions; chat/preview clicks should not steal keyboard focus from typing
- **narrow screens**: automatically hide the right sidebar to avoid crowding
- **active requests**: prompt requests run as cancellable background tasks so resize, scroll, and key handling remain responsive; `Esc` cancels the active request while preserving already streamed assistant content
- **model endpoints**: `/auth` and `/endpoints` open the endpoint manager modal in TUI; endpoints include ID, name, base URL, API key, protocol (`chat` or `responses`), default model, enabled state, and JSON request params. `/models` aggregates models from all enabled endpoints and uses `endpoint/model` references when needed.

Current collaboration behavior:
- **Build**: default execution-oriented mode
- **Plan**: planning-oriented mode that keeps `prompt` / `command` / `shell` available, but restricts agent tool exposure and renders plan/decision cards in chat
- **switching**: `Shift+Tab` toggles `Build` / `Plan`; `EnterPlanMode` / `ExitPlanMode` can also switch modes from model tool calls, and the TUI mode hint stays synchronized
- **plan UI**: latest plan replaces prior plan card; `TodoWrite` shows a Codex-style `Updated Plan` tree (`✔`/`□`); decision cards support `↑` / `↓` / `Enter` and custom input
- **user questions**: `AskUserQuestion` renders a decision card in TUI, prompts for terminal input in REPL, and reports non-interactive inability to answer in headless mode

Runtime consistency notes:
- `TUI`、`REPL` 和 `headless` 启动时会按项目路径加载适用的 `AGENTS.md` / `CLAUDE.md`；文件、搜索和 shell 工具访问子目录时会补充加载更深层规则
- `.codeflow/SYSTEM.md` 可替换默认 system prompt，`.codeflow/APPEND_SYSTEM.md` 可追加项目级 system prompt 规则
- 文件和搜索工具默认支持工作区相对路径，并限制在当前工作区内；`tools.security_level: simple` 是默认轻量安全，`strict` 恢复读前写/mtime 防护；`tools.allow_workspace_escape: true` 可显式允许工作区外路径
- Slash commands should parse quoted arguments consistently with `CommandRegistry.parse`; commands that need UI/runtime side effects should return `CommandAction` entries instead of calling TUI-only methods directly.
- Model endpoint configuration lives under `model.endpoints`; legacy `model.base_url` / `api_key` / `request_params` fields remain supported and synchronize with the active endpoint. Disabled endpoints must not be selected while any enabled endpoint exists.
- `/plan` and Markdown commands can start agent turns with explicit collaboration mode, model, and allowed-tool restrictions; `/review` uses a read/search/diff-only tool set.
- `/mention` loads UTF-8 files or bounded directory expansions into both active agent context and session file context.
- `Bash` 工具是单次 shell 调用，不提供持久 shell session；支持显式 `workdir`，后台任务通过 `Monitor` 读取 stdout/stderr、列出和停止
- 统一工具执行器会应用默认工具超时；只读工具可同轮并发，文件修改和进程工具按模型请求顺序串行
- `Verify` 会记录最近一次验证状态，TUI 状态条和侧栏会同步显示；`/verify` 可自动发现常见项目测试命令
- `Agent` SubAgent 默认只开放只读工具；只有显式 `allow_writes=true`（Markdown 命令为 `allow-writes: true`）时才允许文件写入或进程执行类工具
- SubAgent 执行轮数和运行超时统一由 `subagent.default_max_turns` / `subagent.default_timeout` 控制，默认分别为 50 轮和 1800 秒
- 会话历史会保存 tool call 元数据、tool message 关联以及上下文摘要状态，恢复时尽量重建等价上下文

Entry point: `codeflow/__main__.py`

## Documentation

- [Commands](docs/COMMANDS.md) - Detailed command reference and workflows
- [Architecture](docs/ARCHITECTURE.md) - In-depth architecture and data flow
- [Style Guide](docs/STYLE.md) - Coding conventions and standards

## AI Agent Instructions

- **TDD Required**: Always write tests before implementing features. Run `pytest tests/ -v` after changes.
- **Testing**: Cover all new code with unit and integration tests. Include edge cases (nulls, empty arrays, errors).
- **Verification**: Ensure the app starts (`python3 -m codeflow`) and works correctly.
- **Dependencies**: Modify `pyproject.toml` for dependencies; never install manually.
- **Documentation**: Update README.md and AGENTS.md when UI features change.
- **Code Style**: Follow PEP 8, use type hints, `snake_case` for functions/variables, `PascalCase` for classes.
- **Async**: Use `async/await` properly; test async code with `pytest-asyncio`.

This file provides guidance to Agent when working with code in this repository.

Think Before Coding
Don't assume. Don't hide confusion. Surface tradeoffs.
Before implementing:

•State your assumptions explicitly. If uncertain, ask.
•If multiple interpretations exist, present them - don't pick silently.
•If a simpler approach exists, say so. Push back when warranted.
•If something is unclear, stop. Name what's confusing. Ask.

Simplicity First
Minimum code that solves the problem. Nothing speculative.
•No features beyond what was asked.
•No abstractions for single-use code.
•No "flexibility" or "configurability" that wasn't requested.
•No error handling for impossible scenarios.
•If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

Surgical Changes
Touch only what you must. Clean up only your own mess.
When editing existing code:

•Don't "improve" adjacent code, comments, or formatting.
•Don't refactor things that aren't broken.
•Match existing style, even if you'd do it differently.
•If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:

•Remove imports/variables/functions that YOUR changes made unused.
•Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

Goal-Driven Execution
Define success criteria. Loop until verified.
Transform tasks into verifiable goals:

•"Add validation" → "Write tests for invalid inputs, then make them pass"
•"Fix the bug" → "Write a test that reproduces it, then make it pass"
•"Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:

[Step] → verify: [check]
[Step] → verify: [check]
[Step] → verify: [check]
Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.
These guidelines are working if: fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

*Last updated: 2026-05-30*
