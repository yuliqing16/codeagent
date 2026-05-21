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
| `/help` | List available commands | Uses the active command registry |
| `/about` | Show CodeFlow, Python, platform, and model info | Useful for debugging environment issues |
| `/auth` | Configure API key, base URL, and model | Interactive multi-step flow |
| `/model [model_id]` | Select or list models | Without args, tries to fetch model list |
| `/tools` | List registered tools | Reflects the active runtime |
| `/skills` | List available skills | Reads loaded SKILL.md files |
| `/skill <name> [input]` | Manually activate a skill | Runs inline or as configured by the skill |
| `/chat save|list|resume|delete [name]` | Manage saved sessions | Requires a session manager |
| `/clear` | Clear conversation context | Does not delete saved sessions |
| `/compress` | Compress conversation context | Runs summarization when context is large enough |
| `/stats` | Show context usage statistics | Opens modal with detailed breakdown |
| `/verify [command]` | Run verification | Auto-detects tests when command is omitted |
| `/diff [absolute-file-path]` | Show CodeFlow-tracked changes | Omitting the path shows all tracked changed files |
| `/format <absolute-file-path>` | Format a source file | Built-in formatter currently supports Python whitespace normalization |
| `/revert <absolute-file-path>` | Revert a tracked file | Restores CodeFlow's session snapshot |
| `/monitor list` | List background shell tasks | Uses the `Monitor` tool |
| `/monitor read <task_id> [lines]` | Read background task output | Defaults to 50 lines |
| `/monitor stop <task_id> [signal]` | Stop a background task | Defaults to `SIGTERM` |
| `/eval <tasks.jsonl|tasks.json> [--report report.md]` | Run eval tasks | Each task is processed then verified |
| `/init` | Generate project documentation | Uses project-initialization skill |
| `/quit` | Exit the application | Saves normal session state |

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
/monitor read task-123 100
/monitor stop task-123 SIGTERM
```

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
