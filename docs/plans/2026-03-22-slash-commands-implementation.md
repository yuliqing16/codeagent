# Slash Commands Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 为 CodeFlow CLI 添加斜杠命令系统，支持 `/model`、`/auth` 等命令

**Architecture:** 命令注册表模式，类似现有 ToolRegistry。命令基类定义接口，具体命令实现后注册到注册表，输入解析后分发执行。

**Tech Stack:** Python 3.11+, Pydantic, Textual TUI

---

## Task 1: 命令基类和注册表

**Files:**
- Create: `codeflow/commands/__init__.py`
- Create: `codeflow/commands/base.py`
- Create: `codeflow/commands/registry.py`
- Test: `tests/commands/__init__.py`
- Test: `tests/commands/test_registry.py`

**Step 1: Write the failing test**

```python
# tests/commands/__init__.py
"""Tests for slash commands"""
```

```python
# tests/commands/test_registry.py
"""Tests for command registry"""

import pytest
from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.commands.registry import CommandRegistry


class MockCommand(BaseCommand):
    """Mock command for testing"""
    name = "mock"
    description = "A mock command"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(success=True, message=f"Executed with args: {ctx.args}")


def test_register_command():
    """Test command registration"""
    registry = CommandRegistry()
    cmd = MockCommand()
    registry.register(cmd)
    
    assert registry.get("mock") == cmd


def test_get_nonexistent_command():
    """Test getting non-existent command"""
    registry = CommandRegistry()
    
    assert registry.get("nonexistent") is None


def test_list_commands():
    """Test listing all commands"""
    registry = CommandRegistry()
    registry.register(MockCommand())
    
    commands = registry.list_commands()
    
    assert len(commands) == 1
    assert commands[0].name == "mock"


def test_parse_command():
    """Test command parsing"""
    registry = CommandRegistry()
    
    # Simple command
    name, args = registry.parse("/mock")
    assert name == "mock"
    assert args == []
    
    # Command with args
    name, args = registry.parse("/mock arg1 arg2")
    assert name == "mock"
    assert args == ["arg1", "arg2"]
    
    # Not a command
    name, args = registry.parse("hello world")
    assert name is None
    assert args == []


def test_is_command():
    """Test command detection"""
    registry = CommandRegistry()
    
    assert registry.is_command("/mock") is True
    assert registry.is_command("hello") is False
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/commands/test_registry.py -v`
Expected: FAIL with "No module named 'codeflow.commands'"

**Step 3: Write minimal implementation**

```python
# codeflow/commands/__init__.py
"""Slash commands for CodeFlow CLI"""

from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.commands.registry import CommandRegistry

__all__ = ["BaseCommand", "CommandContext", "CommandResult", "CommandRegistry"]
```

```python
# codeflow/commands/base.py
"""Base classes for slash commands"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from codeflow.tui.app import CodeFlowApp


@dataclass
class CommandContext:
    """Context for command execution"""
    app: "CodeFlowApp"
    args: list[str]
    raw_input: str


@dataclass
class CommandResult:
    """Result of command execution"""
    success: bool
    message: str = ""
    require_input: bool = False
    prompt: str = ""


class BaseCommand(ABC):
    """Base class for all slash commands"""
    
    name: str
    description: str
    
    @abstractmethod
    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the command"""
        pass
    
    def get_help(self) -> str:
        """Get help text for this command"""
        return f"/{self.name} - {self.description}"
```

```python
# codeflow/commands/registry.py
"""Command registry for managing slash commands"""

from typing import Optional
from codeflow.commands.base import BaseCommand


class CommandRegistry:
    """Registry for slash commands"""
    
    def __init__(self):
        self._commands: dict[str, BaseCommand] = {}
    
    def register(self, command: BaseCommand) -> None:
        """Register a command"""
        self._commands[command.name] = command
    
    def get(self, name: str) -> Optional[BaseCommand]:
        """Get a command by name"""
        return self._commands.get(name)
    
    def list_commands(self) -> list[BaseCommand]:
        """List all registered commands"""
        return list(self._commands.values())
    
    def parse(self, text: str) -> tuple[Optional[str], list[str]]:
        """Parse command text into name and args
        
        Returns:
            (command_name, args) or (None, []) if not a command
        """
        text = text.strip()
        if not text.startswith("/"):
            return None, []
        
        parts = text[1:].split()
        if not parts:
            return None, []
        
        name = parts[0]
        args = parts[1:]
        return name, args
    
    def is_command(self, text: str) -> bool:
        """Check if text is a command"""
        return text.strip().startswith("/")
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/commands/test_registry.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/commands/ tests/commands/
git commit -m "feat(commands): add base classes and registry"
```

---

## Task 2: 内置命令实现

**Files:**
- Create: `codeflow/commands/builtin.py`
- Test: `tests/commands/test_builtin.py`

**Step 1: Write the failing test**

```python
# tests/commands/test_builtin.py
"""Tests for built-in commands"""

import pytest
from unittest.mock import MagicMock, AsyncMock

from codeflow.commands.base import CommandContext, CommandResult
from codeflow.commands.builtin import (
    HelpCommand, ClearCommand, AboutCommand,
    ToolsCommand, SkillsCommand, QuitCommand
)


@pytest.fixture
def mock_app():
    """Create mock app"""
    app = MagicMock()
    app.model_client = MagicMock()
    app.model_client.current_model = "gpt-4"
    app.agent = MagicMock()
    app.agent.list_skills = MagicMock(return_value=["skill1", "skill2"])
    app.tools = MagicMock()
    app.tools.list_tools = MagicMock(return_value=["read_file", "write_file"])
    app.exit = MagicMock()
    return app


def test_help_command():
    """Test help command"""
    cmd = HelpCommand()
    assert cmd.name == "help"
    assert "help" in cmd.description.lower()


@pytest.mark.asyncio
async def test_help_execute(mock_app):
    """Test help command execution"""
    cmd = HelpCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/help")
    
    # Mock registry
    from codeflow.commands.registry import CommandRegistry
    registry = CommandRegistry()
    registry.register(cmd)
    mock_app.command_registry = registry
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "Available commands" in result.message


@pytest.mark.asyncio
async def test_clear_command(mock_app):
    """Test clear command execution"""
    cmd = ClearCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/clear")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    mock_app.action_clear_context.assert_called_once()


@pytest.mark.asyncio
async def test_about_command(mock_app):
    """Test about command execution"""
    cmd = AboutCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/about")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "CodeFlow" in result.message


@pytest.mark.asyncio
async def test_tools_command(mock_app):
    """Test tools command execution"""
    cmd = ToolsCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/tools")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "read_file" in result.message


@pytest.mark.asyncio
async def test_skills_command(mock_app):
    """Test skills command execution"""
    cmd = SkillsCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/skills")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "skill1" in result.message


@pytest.mark.asyncio
async def test_quit_command(mock_app):
    """Test quit command execution"""
    cmd = QuitCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/quit")
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    mock_app.exit.assert_called_once()
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/commands/test_builtin.py -v`
Expected: FAIL with "cannot import name 'HelpCommand'"

**Step 3: Write minimal implementation**

```python
# codeflow/commands/builtin.py
"""Built-in slash commands"""

import sys
from codeflow.commands.base import BaseCommand, CommandContext, CommandResult


class HelpCommand(BaseCommand):
    """Show available commands"""
    
    name = "help"
    description = "Show available commands"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        commands = ctx.app.command_registry.list_commands()
        lines = ["Available commands:"]
        for cmd in sorted(commands, key=lambda c: c.name):
            lines.append(f"  /{cmd.name} - {cmd.description}")
        return CommandResult(success=True, message="\n".join(lines))


class ClearCommand(BaseCommand):
    """Clear conversation context"""
    
    name = "clear"
    description = "Clear conversation context"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        ctx.app.action_clear_context()
        return CommandResult(success=True, message="Context cleared")


class AboutCommand(BaseCommand):
    """Show system information"""
    
    name = "about"
    description = "Show system information"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        import platform
        from codeflow import __version__
        
        info = [
            f"CodeFlow v{__version__}",
            f"Python {sys.version.split()[0]}",
            f"Platform: {platform.system()} {platform.release()}",
            f"Model: {ctx.app.model_client.current_model or 'Not selected'}",
        ]
        return CommandResult(success=True, message="\n".join(info))


class ToolsCommand(BaseCommand):
    """List available tools"""
    
    name = "tools"
    description = "List available tools"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        tools = ctx.app.tools.list_tools()
        if tools:
            lines = ["Available tools:"]
            for tool in tools:
                lines.append(f"  - {tool}")
            return CommandResult(success=True, message="\n".join(lines))
        return CommandResult(success=True, message="No tools available")


class SkillsCommand(BaseCommand):
    """List available skills"""
    
    name = "skills"
    description = "List available skills"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        skills = ctx.app.agent.list_skills()
        if skills:
            lines = ["Available skills:"]
            for skill in skills:
                lines.append(f"  - {skill}")
            return CommandResult(success=True, message="\n".join(lines))
        return CommandResult(success=True, message="No skills available")


class QuitCommand(BaseCommand):
    """Exit the application"""
    
    name = "quit"
    description = "Exit the application"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        ctx.app.exit()
        return CommandResult(success=True, message="Goodbye!")


class ExportCommand(BaseCommand):
    """Export conversation"""
    
    name = "export"
    description = "Export conversation history"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        # TODO: Implement export
        return CommandResult(success=True, message="Export not yet implemented")


class CompressCommand(BaseCommand):
    """Compress conversation context"""
    
    name = "compress"
    description = "Compress conversation context"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        # TODO: Implement compression
        return CommandResult(success=True, message="Compress not yet implemented")
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/commands/test_builtin.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/commands/builtin.py tests/commands/test_builtin.py
git commit -m "feat(commands): add built-in commands (help, clear, about, tools, skills, quit)"
```

---

## Task 3: 添加 save_settings 函数

**Files:**
- Modify: `codeflow/config/settings.py`
- Test: `tests/config/test_settings.py`

**Step 1: Write the failing test**

```python
# Add to tests/config/test_settings.py

import tempfile
import os
from pathlib import Path

from codeflow.config.settings import Settings, save_settings, ModelSettings


def test_save_settings():
    """Test saving settings to file"""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "config.yaml"
        
        settings = Settings(
            model=ModelSettings(
                base_url="https://api.example.com/v1",
                api_key="test-key",
                current_model="gpt-4"
            )
        )
        
        save_settings(settings, config_path)
        
        # Verify file was created
        assert config_path.exists()
        
        # Verify content
        content = config_path.read_text()
        assert "base_url: https://api.example.com/v1" in content
        assert "current_model: gpt-4" in content
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/config/test_settings.py::test_save_settings -v`
Expected: FAIL with "cannot import name 'save_settings'"

**Step 3: Write minimal implementation**

Add to `codeflow/config/settings.py`:

```python
def save_settings(settings: Settings, config_path: Optional[Path] = None) -> None:
    """Save settings to file
    
    Args:
        settings: Settings to save
        config_path: Path to save to. Defaults to global config path.
    """
    from codeflow.config.paths import get_global_config_path
    
    if config_path is None:
        config_path = get_global_config_path()
    
    # Ensure directory exists
    config_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Convert to dict and write
    data = settings.model_dump()
    
    # Mask API key in file (use env var reference)
    if "model" in data and "api_key" in data["model"]:
        data["model"]["api_key"] = "${OPENAI_API_KEY}"
    
    content = yaml.dump(data, default_flow_style=False, sort_keys=False)
    config_path.write_text(content)
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/config/test_settings.py::test_save_settings -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/config/settings.py tests/config/test_settings.py
git commit -m "feat(config): add save_settings function"
```

---

## Task 4: Model 命令实现

**Files:**
- Modify: `codeflow/commands/builtin.py`
- Test: `tests/commands/test_builtin.py`

**Step 1: Write the failing test**

```python
# Add to tests/commands/test_builtin.py

from codeflow.commands.builtin import ModelCommand


@pytest.mark.asyncio
async def test_model_command_with_api(mock_app):
    """Test model command with API model list"""
    cmd = ModelCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/model")
    
    # Mock list_models
    mock_app.model_client.list_models = AsyncMock(return_value=[
        MagicMock(id="gpt-4", owned_by="openai"),
        MagicMock(id="gpt-3.5-turbo", owned_by="openai"),
    ])
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
    assert "gpt-4" in result.message or result.require_input is True
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/commands/test_builtin.py::test_model_command_with_api -v`
Expected: FAIL

**Step 3: Write minimal implementation**

Add to `codeflow/commands/builtin.py`:

```python
class ModelCommand(BaseCommand):
    """Select or change the current model"""
    
    name = "model"
    description = "Select AI model"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        # If model ID provided as argument, use it directly
        if ctx.args:
            model_id = ctx.args[0]
            ctx.app.model_client.current_model = model_id
            return CommandResult(success=True, message=f"Model set to: {model_id}")
        
        # Otherwise, fetch models from API
        try:
            models = await ctx.app.model_client.list_models()
            if not models:
                return CommandResult(
                    success=True,
                    message="No models available. Use /model <model_id> to set manually."
                )
            
            lines = ["Available models:"]
            for i, m in enumerate(models[:20], 1):  # Limit to 20
                lines.append(f"  {i}. {m.id}")
            
            lines.append("")
            lines.append("Use /model <model_id> to select a model")
            
            return CommandResult(success=True, message="\n".join(lines))
        except Exception as e:
            return CommandResult(
                success=True,
                message=f"Could not fetch models: {e}\nUse /model <model_id> to set manually."
            )
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/commands/test_builtin.py::test_model_command_with_api -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/commands/builtin.py tests/commands/test_builtin.py
git commit -m "feat(commands): add model command"
```

---

## Task 5: Auth 命令实现

**Files:**
- Modify: `codeflow/commands/builtin.py`
- Test: `tests/commands/test_builtin.py`

**Step 1: Write the failing test**

```python
# Add to tests/commands/test_builtin.py

from codeflow.commands.builtin import AuthCommand


@pytest.mark.asyncio
async def test_auth_command_start(mock_app):
    """Test auth command initial prompt"""
    cmd = AuthCommand()
    ctx = CommandContext(app=mock_app, args=[], raw_input="/auth")
    
    result = await cmd.execute(ctx)
    
    assert result.require_input is True
    assert "API Key" in result.prompt
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/commands/test_builtin.py::test_auth_command_start -v`
Expected: FAIL

**Step 3: Write minimal implementation**

Add to `codeflow/commands/builtin.py`:

```python
import os

class AuthCommand(BaseCommand):
    """Configure API authentication"""
    
    name = "auth"
    description = "Configure API authentication (key, base URL, model)"
    
    # State machine for multi-step auth
    _states = {
        "start": "api_key",
        "api_key": "base_url",
        "base_url": "model",
        "model": "done",
    }
    
    def __init__(self):
        self._pending_state: dict = {}
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        app = ctx.app
        session_id = id(app)  # Use app id as session key
        
        # Check if we're in a multi-step flow
        state = self._pending_state.get(session_id)
        
        if state is None:
            # Start new auth flow
            self._pending_state[session_id] = "api_key"
            current_key = app.settings.model.api_key
            masked = self._mask_key(current_key) if current_key else "not set"
            return CommandResult(
                success=True,
                require_input=True,
                prompt=f"Enter API Key (current: {masked}):"
            )
        
        # Handle input based on current state
        user_input = ctx.raw_input
        settings = app.settings
        
        if state == "api_key":
            settings.model.api_key = user_input
            self._pending_state[session_id] = "base_url"
            return CommandResult(
                success=True,
                require_input=True,
                prompt=f"Enter Base URL (current: {settings.model.base_url}):"
            )
        
        elif state == "base_url":
            settings.model.base_url = user_input.rstrip("/")
            app.model_client.base_url = settings.model.base_url
            self._pending_state[session_id] = "model"
            
            # Try to fetch models
            try:
                models = await app.model_client.list_models()
                lines = ["Select model:"]
                for i, m in enumerate(models[:10], 1):
                    lines.append(f"  {i}. {m.id}")
                lines.append(f"  Or enter model ID directly")
                del self._pending_state[session_id]
                return CommandResult(
                    success=True,
                    require_input=True,
                    prompt="\n".join(lines)
                )
            except Exception:
                del self._pending_state[session_id]
                return CommandResult(
                    success=True,
                    require_input=True,
                    prompt="Enter model ID:"
                )
        
        return CommandResult(success=True, message="Auth configuration cancelled")
    
    def _mask_key(self, key: str) -> str:
        """Mask API key for display"""
        if len(key) <= 8:
            return "****"
        return key[:4] + "****" + key[-4:]


# Global state for auth flow (simple approach)
_auth_state: dict[int, str] = {}
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/commands/test_builtin.py::test_auth_command_start -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/commands/builtin.py tests/commands/test_builtin.py
git commit -m "feat(commands): add auth command with multi-step flow"
```

---

## Task 6: Chat 命令实现（会话管理）

**Files:**
- Modify: `codeflow/commands/builtin.py`
- Test: `tests/commands/test_builtin.py`

**Step 1: Write the failing test**

```python
# Add to tests/commands/test_builtin.py

from codeflow.commands.builtin import ChatCommand


@pytest.mark.asyncio
async def test_chat_list_command(mock_app):
    """Test chat list subcommand"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=["list"], raw_input="/chat list")
    
    mock_app.session_manager.list_sessions = MagicMock(return_value=[
        MagicMock(session_id="s1", model="gpt-4", created_at="2024-01-01")
    ])
    
    result = await cmd.execute(ctx)
    
    assert result.success is True


@pytest.mark.asyncio
async def test_chat_save_command(mock_app):
    """Test chat save subcommand"""
    cmd = ChatCommand()
    ctx = CommandContext(app=mock_app, args=["save", "test-session"], raw_input="/chat save test-session")
    
    mock_app.session_manager.save_session = MagicMock()
    
    result = await cmd.execute(ctx)
    
    assert result.success is True
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/commands/test_builtin.py::test_chat_list_command -v`
Expected: FAIL

**Step 3: Write minimal implementation**

Add to `codeflow/commands/builtin.py`:

```python
class ChatCommand(BaseCommand):
    """Manage conversation sessions"""
    
    name = "chat"
    description = "Manage conversation sessions (save, list, resume, delete)"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(
                success=True,
                message="Usage: /chat <save|list|resume|delete> [name]"
            )
        
        subcommand = ctx.args[0]
        
        if subcommand == "list":
            sessions = ctx.app.session_manager.list_sessions()
            if not sessions:
                return CommandResult(success=True, message="No saved sessions")
            
            lines = ["Saved sessions:"]
            for s in sessions:
                lines.append(f"  - {s.session_id} ({s.model})")
            return CommandResult(success=True, message="\n".join(lines))
        
        elif subcommand == "save":
            name = ctx.args[1] if len(ctx.args) > 1 else None
            ctx.app.session_manager.save_session(name)
            return CommandResult(success=True, message=f"Session saved" + (f" as {name}" if name else ""))
        
        elif subcommand == "resume":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /chat resume <name>")
            name = ctx.args[1]
            # TODO: Implement session resume
            return CommandResult(success=True, message=f"Session resume not yet implemented")
        
        elif subcommand == "delete":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /chat delete <name>")
            name = ctx.args[1]
            # TODO: Implement session delete
            return CommandResult(success=True, message=f"Session delete not yet implemented")
        
        else:
            return CommandResult(
                success=True,
                message=f"Unknown subcommand: {subcommand}. Use save, list, resume, or delete."
            )
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/commands/test_builtin.py::test_chat_list_command tests/commands/test_builtin.py::test_chat_save_command -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/commands/builtin.py tests/commands/test_builtin.py
git commit -m "feat(commands): add chat command for session management"
```

---

## Task 7: 集成到 TUI

**Files:**
- Modify: `codeflow/tui/widgets/input.py`
- Modify: `codeflow/tui/app.py`

**Step 1: Modify input widget to detect commands**

```python
# codeflow/tui/widgets/input.py
"""Input widget for user messages"""

from textual.widgets import Input
from textual.message import Message


class UserInput(Input):
    """User input field"""
    
    DEFAULT_CSS = """
    UserInput {
        dock: bottom;
        margin: 1;
    }
    """
    
    class MessageSubmitted(Message):
        """Posted when user submits a regular message"""
        def __init__(self, text: str):
            super().__init__()
            self.text = text
    
    class CommandSubmitted(Message):
        """Posted when user submits a slash command"""
        def __init__(self, text: str):
            super().__init__()
            self.text = text
    
    def on_input_submitted(self, event: Input.Submitted):
        """Handle Input.Submitted message from parent class"""
        if self.value.strip():
            if self.value.strip().startswith("/"):
                self.post_message(self.CommandSubmitted(self.value))
            else:
                self.post_message(self.MessageSubmitted(self.value))
            self.value = ""
```

**Step 2: Modify app to handle commands**

Add to `codeflow/tui/app.py` imports:

```python
from codeflow.commands.registry import CommandRegistry
from codeflow.commands.builtin import (
    HelpCommand, ClearCommand, AboutCommand,
    ToolsCommand, SkillsCommand, QuitCommand,
    ModelCommand, AuthCommand, ChatCommand,
    ExportCommand, CompressCommand
)
```

Add to `CodeFlowApp.__init__`:

```python
def __init__(self):
    super().__init__()
    self.settings = load_settings()
    self.session_manager = SessionManager()
    self._tool_call_widgets: dict[str, ToolCallWidget] = {}
    self._init_model_client()
    self._init_tools()
    self._init_agent()
    self._init_commands()  # Add this
    self._stream_buffer = ""


def _init_commands(self):
    """Initialize command registry"""
    self.command_registry = CommandRegistry()
    self.command_registry.register(HelpCommand())
    self.command_registry.register(ClearCommand())
    self.command_registry.register(AboutCommand())
    self.command_registry.register(ToolsCommand())
    self.command_registry.register(SkillsCommand())
    self.command_registry.register(QuitCommand())
    self.command_registry.register(ModelCommand())
    self.command_registry.register(AuthCommand())
    self.command_registry.register(ChatCommand())
    self.command_registry.register(ExportCommand())
    self.command_registry.register(CompressCommand())
```

Add command handler:

```python
async def on_user_input_command_submitted(self, event: UserInput.CommandSubmitted):
    """Handle slash command submission"""
    chat = self.query_one("#chat-panel", ChatWidget)
    command_text = event.text.strip()
    
    # Parse command
    name, args = self.command_registry.parse(command_text)
    
    if name is None:
        chat.add_message("system", "Invalid command format")
        return
    
    command = self.command_registry.get(name)
    if command is None:
        available = [f"/{c.name}" for c in self.command_registry.list_commands()]
        chat.add_message("system", f"Unknown command: {name}\nAvailable: {', '.join(available)}")
        return
    
    # Execute command
    from codeflow.commands.base import CommandContext
    ctx = CommandContext(app=self, args=args, raw_input=command_text)
    
    try:
        result = await command.execute(ctx)
        
        if result.message:
            chat.add_message("system", result.message)
        
        # Save settings if modified
        if name in ("auth", "model"):
            from codeflow.config.settings import save_settings
            save_settings(self.settings)
            
    except Exception as e:
        chat.add_message("system", f"Command error: {str(e)}")
```

**Step 3: Test manually**

Run: `python3 -m codeflow`
Test: Type `/help`, `/about`, `/tools`

**Step 4: Commit**

```bash
git add codeflow/tui/widgets/input.py codeflow/tui/app.py
git commit -m "feat(tui): integrate slash commands into input handling"
```

---

## Task 8: 更新导出和测试

**Files:**
- Modify: `codeflow/commands/__init__.py`

**Step 1: Update exports**

```python
# codeflow/commands/__init__.py
"""Slash commands for CodeFlow CLI"""

from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.commands.registry import CommandRegistry
from codeflow.commands.builtin import (
    HelpCommand, ClearCommand, AboutCommand,
    ToolsCommand, SkillsCommand, QuitCommand,
    ModelCommand, AuthCommand, ChatCommand,
    ExportCommand, CompressCommand
)

__all__ = [
    "BaseCommand", "CommandContext", "CommandResult", "CommandRegistry",
    "HelpCommand", "ClearCommand", "AboutCommand",
    "ToolsCommand", "SkillsCommand", "QuitCommand",
    "ModelCommand", "AuthCommand", "ChatCommand",
    "ExportCommand", "CompressCommand"
]
```

**Step 2: Run all tests**

Run: `pytest tests/ -v`
Expected: All PASS

**Step 3: Commit**

```bash
git add codeflow/commands/__init__.py
git commit -m "feat(commands): update exports"
```

---

## Verification

After all tasks:

1. Run `python3 -m codeflow`
2. Test commands:
   - `/help` - should show all commands
   - `/about` - should show system info
   - `/tools` - should list tools
   - `/model` - should list available models
   - `/auth` - should start auth flow
   - `/clear` - should clear context
