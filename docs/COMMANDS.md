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
| `/stats` | Show context usage statistics | Opens modal with detailed breakdown |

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
