# Commands & Workflows

## Development Commands

### Installation
```bash
pip install -e .
```

For development dependencies:
```bash
pip install -e ".[dev]"
```

### Development Server
```bash
python3 -m codeflow
```

Or use the convenience script:
```bash
./run.sh
```

### Testing
```bash
pytest tests/ -v
```

For full test suite with reports:
```bash
./test.sh
```

### Code Quality
```bash
# No linter configured yet
# Consider adding ruff or black
```

## Common Tasks

### Running Single Test
```bash
pytest tests/path/to/test_file.py -v
```

### Debugging
Run with debug flag to output logs to debug.txt:
```bash
python3 -m codeflow -d -m "your message"
```

### Headless Mode
Execute tasks without TUI:
```bash
python3 -m codeflow -m "your message"
```

## TUI Commands

| Command | Description | Notes |
|---------|-------------|-------|
| `/help` | List available commands | Uses metadata from the active command registry |
| `/status` | Show runtime status | Includes model, context usage, verification, and skill count |
| `/about` | Show CodeFlow, Python, platform, and model info | Useful for debugging environment issues |
| `/auth` | Configure model endpoints | TUI opens the endpoint manager; REPL/headless keep the interactive auth flow |
| `/endpoints` or `/endpoint` | Manage model API endpoints | TUI opens the endpoint manager for key, base URL, protocol, default model, and enabled state |
| `/model [model_id]` or `/models` | Select or list models | TUI opens the model picker when no model ID is provided |
| `/tools` | List registered tools | Reflects the active runtime |
| `/skills` | List available skills | Reads loaded SKILL.md files |
| `/skill <name> [input]` | Manually activate a skill | Runs inline or as configured by the skill |
| `/<skill-name> [input]` | Activate a loaded skill directly | Registered for each loaded skill when the name does not conflict |
| `/plan [prompt]` | Enter Plan mode or start a planning request | Optional prompt runs immediately in Plan mode |
| `/review [target]` | Start a read-only review workflow | Limits the agent to read/search/diff tools |
| `/new` | Start a fresh conversation | Clears active conversation context |
| `/resume [session_id]` | List or resume saved sessions | Argument completion suggests session IDs in the TUI |
| `/chat save|list|resume|delete [name]` | Manage saved sessions | Requires a session manager |
| `/copy` | Copy the latest assistant response | TUI copies to clipboard; non-TUI prints the text |
| `/clear` | Clear conversation context | Does not delete saved sessions |
| `/compress` or `/compact` | Compress conversation context | Runs summarization when context is large enough |
| `/export [path.md]` | Export current session to Markdown | Defaults to `.codeflow/exports/<session>.md` |
| `/mention <file|dir>...` | Add files or directories to context | Skips hidden files in directories, large files, and unreadable files |
| `/stats` | Show context usage statistics | Opens modal with detailed breakdown |
| `/verify [command]` | Run verification | Auto-detects tests when command is omitted |
| `/diff [absolute-file-path]` | Show CodeFlow-tracked changes | Omitting the path shows all tracked changed files |
| `/format <absolute-file-path>` | Format a source file | Built-in formatter currently supports Python whitespace normalization |
| `/revert <absolute-file-path>` | Revert a tracked file | Restores CodeFlow's session snapshot |
| `/monitor list` or `/ps` | List background shell tasks | Uses the `Monitor` tool |
| `/monitor read <task_id> [lines]` | Read background task output | Defaults to 50 lines |
| `/monitor stop <task_id> [signal]` or `/stop <task_id> [signal]` | Stop a background task | Defaults to `SIGTERM` |
| `/eval <tasks.jsonl|tasks.json> [--report report.md]` | Run eval tasks | Each task is processed then verified |
| `/init` | Generate project documentation | Uses project-initialization skill |
| `/quit` | Exit the application | Saves normal session state |

## Command UX

Slash commands share the same parser and executor in TUI, REPL, and headless mode. The parser supports quoted arguments, aliases, fuzzy suggestions for unknown commands, and metadata-rich help output grouped by command category.

The TUI command completer works in two stages:
- Command name completion after `/`, including aliases, categories, argument hints, and command source.
- Argument completion after the first space for common commands. It suggests model IDs, skill names, session IDs, background task IDs, and paths for `/diff`, `/format`, `/revert`, `/review`, `/eval`, and `/mention`.

## Model Endpoints

CodeFlow can keep multiple OpenAI-compatible endpoints in `model.endpoints`. Each endpoint has its own API key, base URL, enabled flag, default model, request parameters, and protocol:

- `protocol: chat` sends requests to `/v1/chat/completions` with `messages` and Chat Completions tool schemas.
- `protocol: responses` sends requests to `/v1/responses` with `input` and Responses-style function tools.
- `/models` aggregates models from every enabled endpoint. When more than one endpoint is available, model IDs are shown as `<endpoint-id>/<model-id>`.
- Selecting `endpoint/model` switches the active endpoint and persists that model as the endpoint default.

Example:

```yaml
model:
  current_endpoint: openai
  current_model: openai/gpt-4o
  endpoints:
    - id: openai
      name: OpenAI
      base_url: https://api.openai.com/v1
      api_key: ${OPENAI_API_KEY}
      protocol: responses
      default_model: gpt-4o
      enabled: true
      request_params:
        reasoning:
          effort: low
    - id: local
      name: Local
      base_url: http://localhost:11434/v1
      api_key: ollama
      protocol: chat
      default_model: llama3
      enabled: true
```

## Custom Markdown Commands

Project and user Markdown commands are loaded at startup:
- Project commands: `./.codeflow/commands/*.md`
- User commands: `~/.codeflow/commands/*.md`

Each file becomes a slash command named after the file stem unless frontmatter provides `name`.

```markdown
---
description: Review a target with repository context
aliases: [rv]
category: Workflow
argument-hint: "[target]"
allowed-tools: [Read, LS, Glob, Grep, Diff, RepoMap]
mode: plan
model: gpt-4o
subagent: false
allow-writes: false
---
Review $ARGUMENTS.

Focus first on $1.
Include this file:
@README.md

Current branch:
!`git branch --show-current`
```

Supported template substitutions:
- `$ARGUMENTS`: all command arguments joined with spaces
- `$1`, `$2`, ...: positional arguments
- `@relative/path`: inline a UTF-8 file from the project root
- `` !`shell` ``: inline shell output from the project root with a short timeout

`allowed-tools`, `mode`, `model`, `subagent`, and `allow-writes` are passed through to the agent turn. With `subagent: true`, TUI, REPL, and headless mode run the rendered command prompt in an isolated SubAgent and store only the returned bridge summary/result in the parent conversation. SubAgent commands default to read-only tools; set `allow-writes: true` only when the command is intended to write files or run process tools. User commands load first, then project commands with the same name override them for that project.

## Harness Commands

### /verify

Runs a project verification command and records the latest status for the TUI status bar and Agent Sidebar.

```bash
/verify
/verify python -m pytest tests/ -q
```

When no command is provided, CodeFlow tries common project conventions:
- Python projects with `pyproject.toml` or `pytest.ini` and `tests/`: `python -m pytest tests/ -q`
- Node projects with `package.json`: `npm test`
- Rust projects with `Cargo.toml`: `cargo test`
- Go projects with `go.mod`: `go test ./...`

### /diff

Shows a unified diff against the session snapshot CodeFlow captured when it first read or edited a file.

```bash
/diff
/diff /absolute/path/to/file.py
```

### /format

Formats a file using CodeFlow's built-in lightweight formatter.

```bash
/format /absolute/path/to/file.py
```

The built-in formatter intentionally stays small and deterministic. Use project-native formatters through `/verify`, `Bash`, or an explicit command when the repository requires black, ruff, prettier, gofmt, or similar tools.

### /revert

Restores a file to CodeFlow's first-observed snapshot for the current session.

```bash
/revert /absolute/path/to/file.py
```

Use this for CodeFlow-tracked session changes only.

### /monitor

Controls background shell tasks created by the Bash tool.

```bash
/monitor list
/ps
/monitor read task-123 100
/monitor stop task-123 SIGTERM
/stop task-123 SIGTERM
```

### /mention

Loads existing files into the active agent context and session file context without waiting for the model to discover them.

```bash
/mention README.md src/codeflow
```

Directories are expanded recursively up to a bounded file count. Hidden directory entries, oversized files, unreadable files, and binary/non-UTF-8 files are skipped.

### /eval

Runs a repeatable coding-agent eval task file. JSONL files contain one task per line; JSON files may contain either a list of tasks or an object with a `tasks` list.

```bash
/eval tasks.jsonl
/eval tasks.json --report reports/eval.md
```

Task schema:

```json
{"id":"task-1","prompt":"Fix the failing test","workdir":"/path/to/repo","verify_command":"python -m pytest tests/ -q"}
```

Fields:
- `id`: stable task identifier
- `prompt`: prompt passed to the agent
- `workdir`: repository/workspace used for verification
- `verify_command`: optional command; omitted tasks use `Verify` auto-discovery

## /stats

Shows detailed context statistics in a modal screen.

**Display includes:**
- Current model and context status
- Token usage with progress bar
- Layer-by-layer breakdown (System, Project Docs, Files, Conversation)
- Budget allocation explanation
- Loaded files list with token counts
- Message type summary

**Keyboard shortcuts in modal:**
- `Esc` or `q`: Close
- `r`: Refresh data

**Example output:**
```
Context Statistics

Model: gpt-4o
Status: OK
Tokens: 50,000 / 128,000 (39.1%)

Layer Details
─────────────────────────────
system          │ 5,000   │ 1   │ 10.0%
project_docs    │ 3,000   │ 2   │ 6.0%
project         │ 10,000  │ 5   │ 20.0%
conversation    │ 32,000  │ 42  │ 64.0%
```
