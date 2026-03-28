# Style Guide

## Code Conventions

### Formatting
- **Style**: Follow PEP 8
- **Type Hints**: Required for all function parameters and return values
- **Line Length**: Recommended 88 characters (Black default)
- **Formatter**: Not yet configured. Recommended: `black`

### Linting
No linter is currently configured. Recommended: `ruff` or `flake8`

Run (once configured):
```bash
ruff check .
# or
flake8 .
```

### Naming Conventions
- **Functions/Variables**: `snake_case`
- **Classes**: `PascalCase`
- **Constants**: `UPPER_SNAKE_CASE`
- **Modules**: `snake_case.py`
- **Private**: Prefix with underscore `_private_var`

### Async
- Use `async def` for I/O-bound functions
- Use `await` properly; avoid blocking calls
- Test async code with `pytest-asyncio`
- Mark tests with `@pytest.mark.asyncio`

### Imports
- Group: standard library, third-party, local
- Sort alphabetically within groups
- Prefer absolute imports over relative

### Docstrings
Use Google or NumPy style docstrings. Example:
```python
def get_user(user_id: int) -> User:
    """Retrieve user from database by ID.

    Args:
        user_id: The unique identifier

    Returns:
        User object or None if not found
    """
```

## Type Checking
- **Tool**: `mypy` (recommended) or `pyright`
- **Command** (if configured): `mypy codeflow/`

Run type checking before committing to catch type errors.

## Pre-commit Hooks
No pre-commit hooks configured yet.

Recommended setup:
```bash
pip install pre-commit
pre-commit install
```

Potential hooks:
- `pre-commit` enforces formatting/linting on staged files
- `mypy` type checking
- `pytest` unit tests
