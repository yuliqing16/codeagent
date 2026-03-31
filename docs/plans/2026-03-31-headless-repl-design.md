# Headless REPL Mode Design

## Overview
Add an interactive headless REPL mode to CodeFlow that runs without the Textual TUI, displaying responses and tool calls directly in the terminal with ANSI colors.

## CLI Entry
```bash
codeflow -t                    # Enter interactive REPL
codeflow --tty                 # Same
```

## Architecture

### New File: `codeflow/repl.py`

**`ReplRunner` class** - manages the REPL loop:
- Initializes model client, tools, and agent (same as `HeadlessRunner`)
- Uses `readline` for input history (Up/Down arrows)
- Handles slash commands internally
- Displays output with ANSI colors

### Output Format
```
━━━ CodeFlow v0.1.0 ━━━  Model: gpt-4o  ━━━

> <user input>

◆ Assistant:
  <streaming content>

  ▸ Tool Call: <name>
    Args: <args>
    ━ Done (45ms)
    Result:
    <result>

  <more content>

> /quit
Goodbye!
```

### Color Scheme
- User input: `\033[36m` (cyan)
- Assistant header: `\033[35m` (magenta)
- Tool call start: `\033[33m` (yellow)
- Tool success: `\033[32m` (green)
- Tool error: `\033[31m` (red)
- Thinking: `\033[90m` (gray)
- Muted text: `\033[90m` (gray)
- Reset: `\033[0m`

### Slash Commands
| Command | Description |
|---------|-------------|
| `/help` | Show available commands |
| `/quit`, `/exit`, `/q` | Exit REPL |
| `/clear` | Clear conversation context |
| `/tools` | List available tools |
| `/skills` | List available skills |
| `/model [id]` | Show or set model |
| `/about` | System information |
| `/history` | Show input history |

### Exit Methods
- `/quit` command
- `Ctrl+D` (EOF)
- `Ctrl+C` (interrupt, show message, continue)

## Integration

### `__main__.py` Changes
```python
parser.add_argument(
    "-t", "--tty",
    action="store_true",
    help="Run in interactive headless REPL mode (no TUI)"
)
```

In `main()`:
```python
if args.tty:
    from codeflow.repl import run_repl
    asyncio.run(run_repl(debug=debug_enabled))
    sys.exit(0)
```

## Differences from `-m` Mode
| Feature | `-m` (single-shot) | `-t` (REPL) |
|---------|-------------------|-------------|
| Input | Single message | Interactive loop |
| Exit | After response | User controlled |
| History | None | readline |
| Commands | None | Slash commands |
| Multi-turn | No | Yes |

## Testing
- Unit tests for command parsing
- Unit tests for output formatting
- Integration test for REPL loop with mocked agent
