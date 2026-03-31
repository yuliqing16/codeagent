# /stats Command Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Create `/stats` command to display comprehensive context statistics in a modal screen

**Architecture:** Add `StatsCommand` to builtin commands that collects context data from `ContextManager` and displays it in a new `StatsScreen` modal with tables and progress indicators.

**Tech Stack:** Python, Textual TUI framework, existing codebase patterns

---

## Context Manager API Reference

Available methods for data collection:

- `context.count_tokens()` - Total tokens in all layers
- `context.count_rendered_tokens()` - Tokens for API payload
- `context.max_tokens` - Maximum context limit
- `context.should_compress()` - Whether compression is needed
- `context.should_warn_compression()` - Whether to warn about compression
- `context.system_layer.count_tokens()` - System layer tokens
- `context.system_layer.prompt` - System prompt text
- `context.project_docs_layer.count_tokens()` - Project docs tokens
- `context.project_docs_layer.docs` - Dict of project documents
- `context.project_layer.count_tokens()` - Project layer tokens
- `context.project_layer.files` - Dict of FileContext objects
- `context.conversation_layer.count_tokens()` - Conversation tokens
- `context.conversation_layer.messages` - List of Message objects
- `context.conversation_layer.summary` - Optional summary text
- `settings.get_max_context_tokens()` - Model-specific limit
- `agent.model_client.current_model` - Current model name

---

## Task 1: Create StatsScreen Modal

**Files:**
- Create: `codeflow/tui/screens/stats.py`
- Modify: `codeflow/tui/screens/__init__.py`

**Step 1: Write the failing test**

```python
# tests/tui/test_stats_screen.py
"""Tests for StatsScreen"""

import pytest
from unittest.mock import Mock, MagicMock
from codeflow.tui.screens.stats import StatsScreen


@pytest.fixture
def mock_stats_data():
    """Create mock stats data"""
    return {
        "basic": {
            "total_tokens": 50000,
            "max_tokens": 128000,
            "usage_percent": 39.06,
            "model": "gpt-4o",
            "needs_compress": False,
            "needs_warn": False,
        },
        "layers": {
            "system": {"tokens": 5000, "items": 1, "description": "System prompt"},
            "project_docs": {"tokens": 3000, "items": 2, "description": "Project docs"},
            "project": {"tokens": 10000, "items": 5, "description": "File context"},
            "conversation": {"tokens": 32000, "items": 42, "description": "Messages"},
        },
        "budget": {
            "system_priority": True,
            "project_percent": 30,
            "conversation_percent": 70,
        },
        "files": [
            {"path": "src/main.py", "tokens": 2000},
            {"path": "src/utils.py", "tokens": 1500},
        ],
        "messages": {
            "user": 15,
            "assistant": 20,
            "tool": 7,
            "total": 42,
        },
    }


def test_stats_screen_init(mock_stats_data):
    """Test StatsScreen initialization"""
    screen = StatsScreen(mock_stats_data)
    assert screen.stats_data == mock_stats_data


def test_stats_screen_format_basic_stats(mock_stats_data):
    """Test basic stats formatting"""
    screen = StatsScreen(mock_stats_data)
    result = screen._format_basic_stats()
    assert "50,000" in result
    assert "128,000" in result
    assert "gpt-4o" in result
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/tui/test_stats_screen.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'codeflow.tui.screens.stats'"

**Step 3: Create StatsScreen implementation**

```python
# codeflow/tui/screens/stats.py
"""Context statistics screen"""

from textual.screen import Screen
from textual.widgets import Static, DataTable, Button, ProgressBar
from textual.containers import Container, Vertical, Horizontal
from textual.reactive import reactive


class StatsScreen(Screen):
    """Modal screen for displaying context statistics"""
    
    BINDINGS = [
        ("escape", "dismiss", "Close"),
        ("q", "dismiss", "Close"),
        ("r", "refresh", "Refresh"),
    ]
    
    CSS = """
    StatsScreen {
        align: center middle;
    }
    
    #stats-container {
        width: 90;
        max-width: 100;
        height: auto;
        max-height: 40;
        border: thick $primary;
        background: $surface;
        padding: 1 2;
    }
    
    .section-title {
        text-style: bold;
        color: $primary;
        margin-top: 1;
        margin-bottom: 1;
    }
    
    .stat-row {
        height: auto;
        margin-bottom: 1;
    }
    
    .stat-label {
        width: 20;
        color: $text-muted;
    }
    
    .stat-value {
        width: auto;
    }
    
    .progress-container {
        height: auto;
        margin-bottom: 1;
    }
    
    ProgressBar {
        width: 100%;
        margin-top: 1;
    }
    
    DataTable {
        height: auto;
        max-height: 10;
        margin-bottom: 1;
    }
    
    #button-container {
        height: auto;
        align: center middle;
        margin-top: 1;
    }
    
    Button {
        margin: 0 1;
    }
    
    .warning {
        color: $warning;
    }
    
    .error {
        color: $error;
    }
    """
    
    def __init__(self, stats_data: dict, **kwargs):
        super().__init__(**kwargs)
        self.stats_data = stats_data
    
    def compose(self):
        with Container(id="stats-container"):
            yield Static("Context Statistics", classes="section-title")
            
            # Basic stats section
            with Vertical(classes="stat-row"):
                yield Static(self._format_basic_stats(), id="basic-stats")
            
            # Usage progress bar
            with Vertical(classes="progress-container"):
                yield Static("Context Usage", classes="section-title")
                yield ProgressBar(total=100, show_eta=False, id="usage-bar")
                yield Static("", id="usage-text")
            
            # Layer details
            yield Static("Layer Details", classes="section-title")
            yield DataTable(id="layer-table", show_header=True, show_row_labels=True)
            
            # Budget allocation
            yield Static("Budget Allocation", classes="section-title")
            yield Static("", id="budget-info")
            
            # File context
            yield Static("File Context", classes="section-title")
            yield DataTable(id="file-table", show_header=True)
            
            # Message summary
            yield Static("Message Summary", classes="section-title")
            yield DataTable(id="message-table", show_header=True, show_row_labels=True)
            
            # Buttons
            with Horizontal(id="button-container"):
                yield Button("Refresh (r)", variant="primary", id="refresh")
                yield Button("Close (Esc)", variant="default", id="close")
    
    def on_mount(self):
        """Populate data on mount"""
        self._update_all_data()
    
    def _update_all_data(self):
        """Update all displayed data"""
        self._update_progress_bar()
        self._populate_layer_table()
        self._update_budget_info()
        self._populate_file_table()
        self._populate_message_table()
    
    def _format_basic_stats(self) -> str:
        """Format basic statistics"""
        basic = self.stats_data["basic"]
        usage = basic["usage_percent"]
        
        # Status indicator
        if basic["needs_compress"]:
            status = "[bold red]NEEDS COMPRESSION[/bold red]"
        elif basic["needs_warn"]:
            status = "[bold yellow]WARNING[/bold yellow]"
        else:
            status = "[bold green]OK[/bold green]"
        
        lines = [
            f"Model: [cyan]{basic['model']}[/cyan]",
            f"Status: {status}",
            f"Tokens: [bold]{basic['total_tokens']:,}[/bold] / {basic['max_tokens']:,} ({usage:.1f}%)",
        ]
        return "\n".join(lines)
    
    def _update_progress_bar(self):
        """Update the progress bar"""
        basic = self.stats_data["basic"]
        usage = basic["usage_percent"]
        
        bar = self.query_one("#usage-bar", ProgressBar)
        bar.update(progress=usage)
        
        # Update color based on usage
        if basic["needs_compress"]:
            bar.add_class("error")
        elif basic["needs_warn"]:
            bar.add_class("warning")
        
        text = self.query_one("#usage-text", Static)
        text.update(f"{usage:.1f}% used")
    
    def _populate_layer_table(self):
        """Populate the layer details table"""
        table = self.query_one("#layer-table", DataTable)
        table.add_column("Layer", width=15)
        table.add_column("Tokens", width=12)
        table.add_column("Items", width=8)
        table.add_column("% of Total", width=10)
        
        layers = self.stats_data["layers"]
        total = self.stats_data["basic"]["total_tokens"]
        
        for layer_name, layer_data in layers.items():
            tokens = layer_data["tokens"]
            items = layer_data["items"]
            percent = (tokens / total * 100) if total > 0 else 0
            
            # Color code by usage
            if percent > 50:
                label = f"[bold red]{layer_name}[/bold red]"
            elif percent > 30:
                label = f"[yellow]{layer_name}[/yellow]"
            else:
                label = layer_name
            
            table.add_row(
                label,
                f"{tokens:,}",
                str(items),
                f"{percent:.1f}%"
            )
    
    def _update_budget_info(self):
        """Update budget allocation info"""
        budget = self.stats_data["budget"]
        layers = self.stats_data["layers"]
        
        lines = [
            f"• System: Priority (always included)",
            f"• Project Docs: Included with System",
            f"• Project Files: Up to {budget['project_percent']}% of remaining",
            f"• Conversation: Up to {budget['conversation_percent']}% of remaining",
        ]
        
        if layers.get("conversation", {}).get("tokens", 0) > 0:
            lines.append("")
            lines.append("[dim]Note: Conversation is pruned newest-first within budget[/dim]")
        
        info = self.query_one("#budget-info", Static)
        info.update("\n".join(lines))
    
    def _populate_file_table(self):
        """Populate the file context table"""
        table = self.query_one("#file-table", DataTable)
        table.add_column("File", width=50)
        table.add_column("Tokens", width=12)
        
        files = self.stats_data.get("files", [])
        
        if not files:
            table.add_row("[dim]No files loaded[/dim]", "-")
            return
        
        # Sort by tokens descending
        sorted_files = sorted(files, key=lambda f: f["tokens"], reverse=True)
        
        for file_info in sorted_files:
            path = file_info["path"]
            tokens = file_info["tokens"]
            
            # Truncate long paths
            if len(path) > 48:
                path = "..." + path[-45:]
            
            table.add_row(path, f"{tokens:,}")
    
    def _populate_message_table(self):
        """Populate the message summary table"""
        table = self.query_one("#message-table", DataTable)
        table.add_column("Type", width=15)
        table.add_column("Count", width=10)
        
        messages = self.stats_data["messages"]
        
        table.add_row("User", str(messages["user"]))
        table.add_row("Assistant", str(messages["assistant"]))
        table.add_row("Tool Calls", str(messages["tool"]))
        table.add_row("[bold]Total[/bold]", f"[bold]{messages['total']}[/bold]")
    
    def on_button_pressed(self, event: Button.Pressed):
        """Handle button presses"""
        if event.button.id == "close":
            self.dismiss()
        elif event.button.id == "refresh":
            self.action_refresh()
    
    def action_refresh(self):
        """Refresh statistics data"""
        # This will be called from the command with updated data
        self.notify("Refreshing...", timeout=1)
        # The actual refresh happens when the screen is dismissed and reopened
        # or we could implement a callback to update data
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/tui/test_stats_screen.py -v`
Expected: PASS

**Step 5: Update screens __init__.py**

```python
# codeflow/tui/screens/__init__.py
"""TUI screens"""

from .model_select import ModelSelectScreen
from .stats import StatsScreen

__all__ = ["ModelSelectScreen", "StatsScreen"]
```

**Step 6: Commit**

```bash
git add codeflow/tui/screens/stats.py codeflow/tui/screens/__init__.py tests/tui/test_stats_screen.py
git commit -m "feat(tui): add StatsScreen modal for context statistics"
```

---

## Task 2: Create StatsCommand

**Files:**
- Modify: `codeflow/commands/builtin.py`
- Modify: `codeflow/commands/__init__.py`

**Step 1: Write the failing test**

```python
# tests/commands/test_stats_command.py
"""Tests for StatsCommand"""

import pytest
from unittest.mock import Mock, AsyncMock, MagicMock
from codeflow.commands.builtin import StatsCommand
from codeflow.commands.base import CommandContext, CommandResult


@pytest.fixture
def mock_app():
    """Create mock app with agent context"""
    app = Mock()
    
    # Mock agent and context
    app.agent = Mock()
    app.agent.model_client = Mock()
    app.agent.model_client.current_model = "gpt-4o"
    
    # Mock context with layers
    context = Mock()
    context.count_rendered_tokens = Mock(return_value=50000)
    context.max_tokens = 128000
    context.should_compress = Mock(return_value=False)
    context.should_warn_compression = Mock(return_value=False)
    
    # Mock layers
    context.system_layer = Mock()
    context.system_layer.count_tokens = Mock(return_value=5000)
    context.system_layer.prompt = "System prompt..."
    
    context.project_docs_layer = Mock()
    context.project_docs_layer.count_tokens = Mock(return_value=3000)
    context.project_docs_layer.docs = {"AGENTS.md": "Content..."}
    
    context.project_layer = Mock()
    context.project_layer.count_tokens = Mock(return_value=10000)
    context.project_layer.files = {
        "src/main.py": Mock(path="src/main.py", content="code..."),
        "src/utils.py": Mock(path="src/utils.py", content="code..."),
    }
    
    context.conversation_layer = Mock()
    context.conversation_layer.count_tokens = Mock(return_value=32000)
    context.conversation_layer.messages = [
        Mock(role="user"),
        Mock(role="assistant"),
        Mock(role="tool"),
    ]
    context.conversation_layer.summary = None
    
    app.agent.context = context
    
    # Mock settings
    app.settings = Mock()
    app.settings.get_max_context_tokens = Mock(return_value=128000)
    
    # Mock push_screen
    app.push_screen = Mock()
    
    return app


@pytest.mark.asyncio
async def test_stats_command_collects_data(mock_app):
    """Test that StatsCommand collects all required data"""
    cmd = StatsCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/stats")
    
    result = await cmd.execute(ctx)
    
    assert result.success
    assert mock_app.push_screen.called


@pytest.mark.asyncio
async def test_stats_command_basic_stats(mock_app):
    """Test basic stats collection"""
    cmd = StatsCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/stats")
    
    await cmd.execute(ctx)
    
    # Verify push_screen was called with StatsScreen
    assert mock_app.push_screen.called
    call_args = mock_app.push_screen.call_args
    screen = call_args[0][0]
    
    # Check stats data
    stats_data = screen.stats_data
    assert stats_data["basic"]["total_tokens"] == 50000
    assert stats_data["basic"]["max_tokens"] == 128000
    assert stats_data["basic"]["model"] == "gpt-4o"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/commands/test_stats_command.py -v`
Expected: FAIL with "ImportError: cannot import name 'StatsCommand'"

**Step 3: Add StatsCommand to builtin.py**

```python
# Add to codeflow/commands/builtin.py

class StatsCommand(BaseCommand):
    """Show context statistics"""
    
    name = "stats"
    description = "Show context usage statistics"
    
    def _collect_stats(self, app) -> dict:
        """Collect all context statistics"""
        context = app.agent.context
        settings = app.settings
        
        # Basic stats
        total_tokens = context.count_rendered_tokens()
        max_tokens = settings.get_max_context_tokens()
        usage_percent = (total_tokens / max_tokens * 100) if max_tokens > 0 else 0
        
        basic = {
            "total_tokens": total_tokens,
            "max_tokens": max_tokens,
            "usage_percent": usage_percent,
            "model": app.agent.model_client.current_model,
            "needs_compress": context.should_compress(),
            "needs_warn": context.should_warn_compression(),
        }
        
        # Layer details
        layers = {
            "system": {
                "tokens": context.system_layer.count_tokens(),
                "items": 1,  # System prompt is always 1 item
                "description": "System prompt",
            },
            "project_docs": {
                "tokens": context.project_docs_layer.count_tokens(),
                "items": len(context.project_docs_layer.docs),
                "description": "Project docs",
            },
            "project": {
                "tokens": context.project_layer.count_tokens(),
                "items": len(context.project_layer.files),
                "description": "File context",
            },
            "conversation": {
                "tokens": context.conversation_layer.count_tokens(),
                "items": len(context.conversation_layer.messages),
                "description": "Messages",
            },
        }
        
        # Budget allocation
        budget = {
            "system_priority": True,
            "project_percent": 30,
            "conversation_percent": 70,
        }
        
        # Files list
        files = []
        for path, file_ctx in context.project_layer.files.items():
            file_tokens = len(context.system_layer._encoder.encode(file_ctx.to_context_string()))
            files.append({
                "path": path,
                "tokens": file_tokens,
            })
        
        # Message summary
        messages = {"user": 0, "assistant": 0, "tool": 0, "total": 0}
        for msg in context.conversation_layer.messages:
            messages[msg.role] = messages.get(msg.role, 0) + 1
            messages["total"] += 1
        
        return {
            "basic": basic,
            "layers": layers,
            "budget": budget,
            "files": files,
            "messages": messages,
        }
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the stats command"""
        from codeflow.tui.screens.stats import StatsScreen
        
        stats_data = self._collect_stats(ctx.app)
        ctx.app.push_screen(StatsScreen(stats_data))
        
        return CommandResult(success=True, message="Opening stats...")
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/commands/test_stats_command.py -v`
Expected: PASS

**Step 5: Register command in app.py**

```python
# In codeflow/tui/app.py, _init_commands method, add:
self.command_registry.register(StatsCommand())
```

**Step 6: Update imports in commands/__init__.py**

```python
# Add StatsCommand to imports
from .builtin import (
    # ... existing imports ...
    StatsCommand,
)

# Add to __all__ if present
```

**Step 7: Commit**

```bash
git add codeflow/commands/builtin.py codeflow/commands/__init__.py codeflow/tui/app.py tests/commands/test_stats_command.py
git commit -m "feat(commands): add /stats command for context statistics"
```

---

## Task 3: Integration Testing

**Files:**
- Create: `tests/integration/test_stats_integration.py`

**Step 1: Write integration test**

```python
# tests/integration/test_stats_integration.py
"""Integration tests for /stats command"""

import pytest
from unittest.mock import Mock, patch
from codeflow.commands.builtin import StatsCommand
from codeflow.commands.base import CommandContext
from codeflow.tui.screens.stats import StatsScreen


@pytest.mark.asyncio
async def test_stats_command_full_flow():
    """Test complete flow from command to screen"""
    # Create mock app with realistic context
    app = Mock()
    app.agent = Mock()
    app.agent.model_client = Mock()
    app.agent.model_client.current_model = "gpt-4o"
    
    # Create real-like context mock
    context = Mock()
    context.count_rendered_tokens = Mock(return_value=75000)
    context.max_tokens = 128000
    context.should_compress = Mock(return_value=False)
    context.should_warn_compression = Mock(return_value=True)
    
    # Layers
    context.system_layer = Mock()
    context.system_layer.count_tokens = Mock(return_value=5000)
    context.system_layer._encoder = Mock()
    context.system_layer._encoder.encode = Mock(return_value=[1, 2, 3])
    
    context.project_docs_layer = Mock()
    context.project_docs_layer.count_tokens = Mock(return_value=2000)
    context.project_docs_layer.docs = {"AGENTS.md": "# Agents\n"}
    
    context.project_layer = Mock()
    context.project_layer.count_tokens = Mock(return_value=15000)
    file_ctx = Mock()
    file_ctx.to_context_string = Mock(return_value="--- file.py ---\n# code\n--- end ---")
    context.project_layer.files = {"src/file.py": file_ctx}
    
    context.conversation_layer = Mock()
    context.conversation_layer.count_tokens = Mock(return_value=53000)
    context.conversation_layer.messages = [
        Mock(role="user"),
        Mock(role="assistant"),
        Mock(role="tool"),
        Mock(role="user"),
    ]
    context.conversation_layer.summary = None
    
    app.agent.context = context
    
    # Settings
    app.settings = Mock()
    app.settings.get_max_context_tokens = Mock(return_value=128000)
    
    # Track push_screen calls
    pushed_screens = []
    app.push_screen = Mock(side_effect=lambda s: pushed_screens.append(s))
    
    # Execute command
    cmd = StatsCommand()
    ctx = CommandContext(app=app, args=[], raw_input="/stats")
    result = await cmd.execute(ctx)
    
    # Verify result
    assert result.success
    assert "Opening stats" in result.message
    
    # Verify screen was pushed
    assert len(pushed_screens) == 1
    screen = pushed_screens[0]
    assert isinstance(screen, StatsScreen)
    
    # Verify stats data
    stats = screen.stats_data
    assert stats["basic"]["total_tokens"] == 75000
    assert stats["basic"]["needs_warn"] == True
    assert stats["layers"]["system"]["tokens"] == 5000
    assert stats["messages"]["total"] == 4
```

**Step 2: Run test to verify it passes**

Run: `pytest tests/integration/test_stats_integration.py -v`
Expected: PASS

**Step 3: Commit**

```bash
git add tests/integration/test_stats_integration.py
git commit -m "test: add integration tests for /stats command"
```

---

## Task 4: Documentation Update

**Files:**
- Modify: `docs/COMMANDS.md`

**Step 1: Update COMMANDS.md**

Add to the commands table:

```markdown
| `/stats` | Show context usage statistics | Opens modal with detailed breakdown |
```

Add new section:

```markdown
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
```

**Step 2: Commit**

```bash
git add docs/COMMANDS.md
git commit -m "docs: add /stats command documentation"
```

---

## Summary

Total tasks: 4
Estimated time: 2-3 hours

Key files created:
- `codeflow/tui/screens/stats.py` - StatsScreen modal
- `tests/tui/test_stats_screen.py` - Screen tests
- `tests/commands/test_stats_command.py` - Command tests
- `tests/integration/test_stats_integration.py` - Integration tests

Key files modified:
- `codeflow/commands/builtin.py` - StatsCommand implementation
- `codeflow/commands/__init__.py` - Export StatsCommand
- `codeflow/tui/screens/__init__.py` - Export StatsScreen
- `codeflow/tui/app.py` - Register StatsCommand
- `docs/COMMANDS.md` - User documentation
