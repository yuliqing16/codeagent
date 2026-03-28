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
python -m codeflow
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
python -m codeflow -d -m "your message"
```

### Headless Mode
Execute tasks without TUI:
```bash
python -m codeflow -m "your message"
```
