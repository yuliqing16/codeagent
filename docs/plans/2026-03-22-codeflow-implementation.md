# CodeFlow Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a Python TUI Code Agent with Textual, supporting OpenAI-compatible APIs, tool calling, skill plugins, and subagent parallel execution.

**Architecture:** Layered monolithic architecture with TUI layer (Textual), Agent core (async), Tool layer, and Model layer. Context management with auto-compression. YAML-based skill plugin system.

**Tech Stack:** Python 3.11+, Textual, httpx, Pydantic, PyYAML, tiktoken

---

## Phase 1: Project Foundation

### Task 1: Initialize Project Structure

**Files:**
- Create: `pyproject.toml`
- Create: `codeflow/__init__.py`
- Create: `codeflow/__main__.py`

**Step 1: Create pyproject.toml**

```toml
[project]
name = "codeflow"
version = "0.1.0"
description = "A Python TUI Code Agent"
requires-python = ">=3.11"
dependencies = [
    "textual>=0.50.0",
    "httpx>=0.27.0",
    "pyyaml>=6.0",
    "rich>=13.0",
    "pydantic>=2.0",
    "tiktoken>=0.5.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
]

[project.scripts]
codeflow = "codeflow.__main__:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

**Step 2: Create codeflow/__init__.py**

```python
"""CodeFlow - A Python TUI Code Agent"""

__version__ = "0.1.0"
```

**Step 3: Create codeflow/__main__.py**

```python
"""CLI entry point"""

import sys
from codeflow.tui.app import CodeFlowApp

def main():
    app = CodeFlowApp()
    app.run()

if __name__ == "__main__":
    main()
```

**Step 4: Create directory structure**

Run: `mkdir -p codeflow/{tui/widgets,tui/screens,agent,tools,skills/builtin,model,config}`

**Step 5: Verify structure**

Run: `ls -la codeflow/`
Expected: All directories present

**Step 6: Commit**

```bash
git init
git add .
git commit -m "feat: initialize project structure"
```

---

### Task 2: Configuration Module

**Files:**
- Create: `codeflow/config/__init__.py`
- Create: `codeflow/config/paths.py`
- Create: `codeflow/config/settings.py`
- Create: `tests/config/test_settings.py`

**Step 1: Write failing test for config paths**

Create: `tests/config/test_settings.py`

```python
import pytest
from pathlib import Path
from codeflow.config.paths import get_global_config_path, get_project_config_path


def test_get_global_config_path():
    path = get_global_config_path()
    assert path.name == "config.yaml"
    assert ".codeflow" in str(path)


def test_get_project_config_path():
    path = get_project_config_path()
    assert path.name == "config.yaml"
    assert ".codeflow" in str(path)
```

**Step 2: Run test to verify it fails**

Run: `mkdir -p tests/config && touch tests/__init__.py tests/config/__init__.py`
Run: `pytest tests/config/test_settings.py -v`
Expected: FAIL with "ModuleNotFoundError"

**Step 3: Create config/__init__.py**

```python
"""Configuration management module"""

from codeflow.config.paths import get_global_config_path, get_project_config_path
from codeflow.config.settings import Settings, load_settings

__all__ = ["get_global_config_path", "get_project_config_path", "Settings", "load_settings"]
```

**Step 4: Create paths.py**

```python
"""Path management for configuration files"""

from pathlib import Path


def get_global_config_dir() -> Path:
    """Get global configuration directory (~/.codeflow)"""
    return Path.home() / ".codeflow"


def get_global_config_path() -> Path:
    """Get global config.yaml path"""
    return get_global_config_dir() / "config.yaml"


def get_project_config_dir() -> Path:
    """Get project-level configuration directory (./.codeflow)"""
    return Path.cwd() / ".codeflow"


def get_project_config_path() -> Path:
    """Get project config.yaml path"""
    return get_project_config_dir() / "config.yaml"


def get_skills_dir(global_scope: bool = True) -> Path:
    """Get skills directory"""
    base = get_global_config_dir() if global_scope else get_project_config_dir()
    return base / "skills"
```

**Step 5: Run test to verify it passes**

Run: `pytest tests/config/test_settings.py -v`
Expected: PASS

**Step 6: Write failing test for Settings**

Add to `tests/config/test_settings.py`:

```python
import tempfile
import os
from codeflow.config.settings import Settings, load_settings, DEFAULT_CONFIG


def test_default_settings():
    settings = Settings()
    assert settings.model.base_url == "https://api.openai.com/v1"


def test_settings_from_env():
    os.environ["OPENAI_API_KEY"] = "test-key-123"
    settings = Settings()
    assert settings.model.api_key == "test-key-123"


def test_load_settings_from_file():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        f.write("model:\n  base_url: https://custom.api.com/v1\n")
        f.flush()
        settings = load_settings(f.name)
        assert settings.model.base_url == "https://custom.api.com/v1"
```

**Step 7: Run test to verify it fails**

Run: `pytest tests/config/test_settings.py -v`
Expected: FAIL

**Step 8: Create settings.py**

```python
"""Settings management with YAML and environment variable support"""

import os
import re
from pathlib import Path
from typing import Optional
import yaml
from pydantic import BaseModel, Field


class ModelSettings(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    current_model: str = ""


class AgentSettings(BaseModel):
    max_context_tokens: int = 100000
    auto_compress: bool = True
    require_tool_confirm: bool = False


class ShellToolSettings(BaseModel):
    timeout: int = 30
    blocked_commands: list[str] = Field(default_factory=lambda: ["rm -rf /", "mkfs"])


class ToolSettings(BaseModel):
    shell: ShellToolSettings = Field(default_factory=ShellToolSettings)


class UISettings(BaseModel):
    theme: str = "dark"
    show_preview: bool = True


class SubAgentSettings(BaseModel):
    max_concurrent: int = 3
    default_timeout: int = 300


class Settings(BaseModel):
    model: ModelSettings = Field(default_factory=ModelSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)
    tools: ToolSettings = Field(default_factory=ToolSettings)
    ui: UISettings = Field(default_factory=UISettings)
    subagent: SubAgentSettings = Field(default_factory=SubAgentSettings)


DEFAULT_CONFIG = """# CodeFlow Configuration
model:
  base_url: https://api.openai.com/v1
  api_key: ${OPENAI_API_KEY}
  current_model: ""

agent:
  max_context_tokens: 100000
  auto_compress: true
  require_tool_confirm: false

tools:
  shell:
    timeout: 30
    blocked_commands:
      - "rm -rf /"
      - "mkfs"

ui:
  theme: dark
  show_preview: true

subagent:
  max_concurrent: 3
  default_timeout: 300
"""


def _expand_env_vars(value):
    """Recursively expand ${VAR} environment variables"""
    if isinstance(value, str):
        pattern = r'\$\{([^}]+)\}'
        return re.sub(pattern, lambda m: os.environ.get(m.group(1), ""), value)
    elif isinstance(value, dict):
        return {k: _expand_env_vars(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [_expand_env_vars(item) for item in value]
    return value


def load_settings(config_path: Optional[str] = None) -> Settings:
    """Load settings from file, with fallback to defaults"""
    if config_path and Path(config_path).exists():
        content = Path(config_path).read_text()
        data = yaml.safe_load(content)
        data = _expand_env_vars(data)
        return Settings(**data)
    return Settings()
```

**Step 9: Run test to verify it passes**

Run: `pytest tests/config/test_settings.py -v`
Expected: PASS

**Step 10: Commit**

```bash
git add codeflow/config/ tests/config/
git commit -m "feat: add configuration module with YAML and env var support"
```

---

## Phase 2: Model Layer

### Task 3: OpenAI-Compatible Client

**Files:**
- Create: `codeflow/model/__init__.py`
- Create: `codeflow/model/client.py`
- Create: `tests/model/test_client.py`

**Step 1: Write failing test for model listing**

Create: `tests/model/test_client.py`

```python
import pytest
from codeflow.model.client import OpenAIClient, ModelInfo


@pytest.mark.asyncio
async def test_list_models(httpx_mock):
    httpx_mock.add_response(
        url="https://api.test.com/v1/models",
        json={
            "data": [
                {"id": "gpt-4o", "owned_by": "openai"},
                {"id": "gpt-4o-mini", "owned_by": "openai"},
            ]
        }
    )
    
    client = OpenAIClient(base_url="https://api.test.com/v1", api_key="test-key")
    models = await client.list_models()
    
    assert len(models) == 2
    assert models[0].id == "gpt-4o"
    assert models[1].id == "gpt-4o-mini"


@pytest.mark.asyncio
async def test_model_info():
    info = ModelInfo(id="test-model", owned_by="test")
    assert info.id == "test-model"
```

**Step 2: Run test to verify it fails**

Run: `mkdir -p tests/model && touch tests/model/__init__.py`
Run: `pytest tests/model/test_client.py -v`
Expected: FAIL

**Step 3: Create model/__init__.py**

```python
"""Model layer for OpenAI-compatible APIs"""

from codeflow.model.client import OpenAIClient, ModelInfo

__all__ = ["OpenAIClient", "ModelInfo"]
```

**Step 4: Create client.py**

```python
"""OpenAI-compatible API client"""

import json
from dataclasses import dataclass
from typing import AsyncIterator, Optional
import httpx


@dataclass
class ModelInfo:
    """Model information from API"""
    id: str
    owned_by: str = "unknown"


@dataclass
class StreamChunk:
    """Streaming response chunk"""
    content: str = ""
    tool_call: Optional[dict] = None
    finish_reason: Optional[str] = None


class OpenAIClient:
    """OpenAI-compatible API client"""
    
    def __init__(self, base_url: str, api_key: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.current_model: str = ""
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=120.0)
        return self._client
    
    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None
    
    async def list_models(self) -> list[ModelInfo]:
        """Fetch available models from API"""
        resp = await self.client.get(
            f"{self.base_url}/v1/models",
            headers={"Authorization": f"Bearer {self.api_key}"}
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            ModelInfo(id=m["id"], owned_by=m.get("owned_by", "unknown"))
            for m in data.get("data", [])
        ]
    
    async def stream(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None
    ) -> AsyncIterator[StreamChunk]:
        """Stream chat completion"""
        model = model or self.current_model
        if not model:
            raise ValueError("No model selected")
        
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
        
        async with self.client.stream(
            "POST",
            f"{self.base_url}/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    chunk = self._parse_chunk(data_str)
                    if chunk:
                        yield chunk
    
    def _parse_chunk(self, data_str: str) -> Optional[StreamChunk]:
        """Parse SSE chunk into StreamChunk"""
        try:
            data = json.loads(data_str)
            delta = data.get("choices", [{}])[0].get("delta", {})
            content = delta.get("content", "")
            tool_calls = delta.get("tool_calls")
            finish_reason = data.get("choices", [{}])[0].get("finish_reason")
            
            tool_call = None
            if tool_calls:
                tc = tool_calls[0]
                tool_call = {
                    "id": tc.get("id"),
                    "name": tc.get("function", {}).get("name"),
                    "arguments": tc.get("function", {}).get("arguments", "")
                }
            
            return StreamChunk(
                content=content,
                tool_call=tool_call,
                finish_reason=finish_reason
            )
        except (json.JSONDecodeError, KeyError, IndexError):
            return None
    
    async def complete(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None
    ) -> str:
        """Non-streaming completion"""
        model = model or self.current_model
        if not model:
            raise ValueError("No model selected")
        
        payload = {
            "model": model,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools
        
        resp = await self.client.post(
            f"{self.base_url}/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
```

**Step 5: Install test dependencies**

Run: `pip install pytest-httpx pytest-asyncio`

**Step 6: Run test to verify it passes**

Run: `pytest tests/model/test_client.py -v`
Expected: PASS

**Step 7: Commit**

```bash
git add codeflow/model/ tests/model/
git commit -m "feat: add OpenAI-compatible API client with streaming support"
```

---

## Phase 3: Tools Layer

### Task 4: Tool Base and Registry

**Files:**
- Create: `codeflow/tools/__init__.py`
- Create: `codeflow/tools/base.py`
- Create: `codeflow/tools/registry.py`
- Create: `tests/tools/test_registry.py`

**Step 1: Write failing test for tool registry**

Create: `tests/tools/test_registry.py`

```python
import pytest
from codeflow.tools.base import BaseTool
from codeflow.tools.registry import ToolRegistry


class MockTool(BaseTool):
    name = "mock_tool"
    description = "A mock tool for testing"
    parameters = {
        "type": "object",
        "properties": {"input": {"type": "string"}},
        "required": ["input"]
    }
    
    async def execute(self, input: str) -> str:
        return f"processed: {input}"


def test_registry_register():
    registry = ToolRegistry()
    tool = MockTool()
    registry.register(tool)
    
    assert "mock_tool" in registry.list_names()
    assert registry.get("mock_tool") == tool


def test_registry_to_openai_tools():
    registry = ToolRegistry()
    registry.register(MockTool())
    
    tools = registry.to_openai_tools()
    assert len(tools) == 1
    assert tools[0]["type"] == "function"
    assert tools[0]["function"]["name"] == "mock_tool"
```

**Step 2: Run test to verify it fails**

Run: `mkdir -p tests/tools && touch tests/tools/__init__.py`
Run: `pytest tests/tools/test_registry.py -v`
Expected: FAIL

**Step 3: Create tools/__init__.py**

```python
"""Tool layer for agent capabilities"""

from codeflow.tools.base import BaseTool
from codeflow.tools.registry import ToolRegistry

__all__ = ["BaseTool", "ToolRegistry"]
```

**Step 4: Create base.py**

```python
"""Base tool interface"""

from abc import ABC, abstractmethod
from typing import Any


class BaseTool(ABC):
    """Base class for all tools"""
    
    name: str
    description: str
    parameters: dict  # JSON Schema
    
    @abstractmethod
    async def execute(self, **kwargs) -> str:
        """Execute the tool and return result"""
        pass
    
    def to_openai_spec(self) -> dict:
        """Convert to OpenAI tool specification"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters
            }
        }
```

**Step 5: Create registry.py**

```python
"""Tool registry for managing available tools"""

from typing import Optional
from codeflow.tools.base import BaseTool


class ToolRegistry:
    """Registry for all available tools"""
    
    def __init__(self):
        self._tools: dict[str, BaseTool] = {}
    
    def register(self, tool: BaseTool):
        """Register a tool"""
        self._tools[tool.name] = tool
    
    def get(self, name: str) -> Optional[BaseTool]:
        """Get a tool by name"""
        return self._tools.get(name)
    
    def list_names(self) -> list[str]:
        """List all registered tool names"""
        return list(self._tools.keys())
    
    def to_openai_tools(self) -> list[dict]:
        """Convert all tools to OpenAI format"""
        return [tool.to_openai_spec() for tool in self._tools.values()]
```

**Step 6: Run test to verify it passes**

Run: `pytest tests/tools/test_registry.py -v`
Expected: PASS

**Step 7: Commit**

```bash
git add codeflow/tools/ tests/tools/
git commit -m "feat: add tool base class and registry"
```

---

### Task 5: File Operations Tools

**Files:**
- Create: `codeflow/tools/file_ops.py`
- Create: `tests/tools/test_file_ops.py`

**Step 1: Write failing test for file_read tool**

Create: `tests/tools/test_file_ops.py`

```python
import pytest
import tempfile
from pathlib import Path
from codeflow.tools.file_ops import FileReadTool, FileWriteTool


@pytest.mark.asyncio
async def test_file_read():
    with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".txt") as f:
        f.write("hello world")
        f.flush()
        
        tool = FileReadTool()
        result = await tool.execute(absolute_path=f.name)
        assert result == "hello world"


@pytest.mark.asyncio
async def test_file_read_not_found():
    tool = FileReadTool()
    result = await tool.execute(absolute_path="/nonexistent/path.txt")
    assert "Error" in result


@pytest.mark.asyncio
async def test_file_write():
    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = Path(tmpdir) / "test.txt"
        
        tool = FileWriteTool()
        result = await tool.execute(
            file_path=str(filepath),
            content="test content"
        )
        assert "Success" in result
        assert filepath.read_text() == "test content"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/tools/test_file_ops.py -v`
Expected: FAIL

**Step 3: Create file_ops.py**

```python
"""File operation tools"""

from pathlib import Path
from codeflow.tools.base import BaseTool


class FileReadTool(BaseTool):
    """Read file contents"""
    
    name = "file_read"
    description = "Read and return the content of a specified file"
    parameters = {
        "type": "object",
        "properties": {
            "absolute_path": {
                "type": "string",
                "description": "The absolute path to the file to read"
            },
            "offset": {
                "type": "integer",
                "description": "Optional: Line number to start reading from"
            },
            "limit": {
                "type": "integer",
                "description": "Optional: Maximum number of lines to read"
            }
        },
        "required": ["absolute_path"]
    }
    
    async def execute(
        self,
        absolute_path: str,
        offset: int = None,
        limit: int = None
    ) -> str:
        try:
            path = Path(absolute_path)
            if not path.exists():
                return f"Error: File not found: {absolute_path}"
            
            content = path.read_text()
            lines = content.splitlines()
            
            if offset is not None:
                lines = lines[offset:]
            if limit is not None:
                lines = lines[:limit]
            
            return "\n".join(lines)
        except Exception as e:
            return f"Error reading file: {str(e)}"


class FileWriteTool(BaseTool):
    """Write content to a file"""
    
    name = "file_write"
    description = "Write content to a specified file"
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The absolute path to the file to write"
            },
            "content": {
                "type": "string",
                "description": "The content to write to the file"
            }
        },
        "required": ["file_path", "content"]
    }
    
    async def execute(self, file_path: str, content: str) -> str:
        try:
            path = Path(file_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            return f"Success: Wrote {len(content)} characters to {file_path}"
        except Exception as e:
            return f"Error writing file: {str(e)}"


class FileListTool(BaseTool):
    """List directory contents"""
    
    name = "list_directory"
    description = "List files and directories in a path"
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The absolute path to the directory to list"
            }
        },
        "required": ["path"]
    }
    
    async def execute(self, path: str) -> str:
        try:
            dir_path = Path(path)
            if not dir_path.exists():
                return f"Error: Directory not found: {path}"
            if not dir_path.is_dir():
                return f"Error: Not a directory: {path}"
            
            items = []
            for item in sorted(dir_path.iterdir()):
                prefix = "📁 " if item.is_dir() else "📄 "
                items.append(f"{prefix}{item.name}")
            return "\n".join(items) if items else "(empty directory)"
        except Exception as e:
            return f"Error listing directory: {str(e)}"
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/tools/test_file_ops.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/tools/file_ops.py tests/tools/test_file_ops.py
git commit -m "feat: add file read, write, and list tools"
```

---

### Task 6: Shell Execution Tool

**Files:**
- Create: `codeflow/tools/shell.py`
- Create: `tests/tools/test_shell.py`

**Step 1: Write failing test for shell tool**

Create: `tests/tools/test_shell.py`

```python
import pytest
from codeflow.tools.shell import ShellExecTool


@pytest.mark.asyncio
async def test_shell_echo():
    tool = ShellExecTool(blocked_commands=[])
    result = await tool.execute(command="echo hello")
    assert "hello" in result


@pytest.mark.asyncio
async def test_shell_blocked():
    tool = ShellExecTool(blocked_commands=["rm -rf"])
    result = await tool.execute(command="rm -rf /test")
    assert "blocked" in result.lower()


@pytest.mark.asyncio
async def test_shell_timeout():
    tool = ShellExecTool(timeout=1, blocked_commands=[])
    result = await tool.execute(command="sleep 10")
    assert "timeout" in result.lower() or "error" in result.lower()
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/tools/test_shell.py -v`
Expected: FAIL

**Step 3: Create shell.py**

```python
"""Shell command execution tool"""

import asyncio
from typing import Optional
from codeflow.tools.base import BaseTool


class ShellExecTool(BaseTool):
    """Execute shell commands"""
    
    name = "shell_exec"
    description = "Execute a shell command and return the output"
    parameters = {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The shell command to execute"
            },
            "timeout": {
                "type": "integer",
                "description": "Optional: Timeout in seconds"
            }
        },
        "required": ["command"]
    }
    
    def __init__(
        self,
        timeout: int = 30,
        blocked_commands: Optional[list[str]] = None
    ):
        self.timeout = timeout
        self.blocked_commands = blocked_commands or ["rm -rf /", "mkfs", "dd if=/dev/zero"]
    
    def _is_blocked(self, command: str) -> bool:
        for blocked in self.blocked_commands:
            if blocked in command:
                return True
        return False
    
    async def execute(self, command: str, timeout: Optional[int] = None) -> str:
        # Check blocked commands
        if self._is_blocked(command):
            return f"Error: Command blocked for safety: {command}"
        
        timeout = timeout or self.timeout
        
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                return f"Error: Command timed out after {timeout}s"
            
            output = []
            if stdout:
                output.append(stdout.decode("utf-8", errors="replace"))
            if stderr:
                output.append(stderr.decode("utf-8", errors="replace"))
            
            result = "\n".join(output).strip()
            if not result:
                result = f"(exit code: {proc.returncode})"
            
            return result
            
        except Exception as e:
            return f"Error executing command: {str(e)}"
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/tools/test_shell.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/tools/shell.py tests/tools/test_shell.py
git commit -m "feat: add shell execution tool with safety checks"
```

---

## Phase 4: Agent Core

### Task 7: Context Manager

**Files:**
- Create: `codeflow/agent/__init__.py`
- Create: `codeflow/agent/context.py`
- Create: `tests/agent/test_context.py`

**Step 1: Write failing test for context manager**

Create: `tests/agent/test_context.py`

```python
import pytest
from codeflow.agent.context import ContextManager, Message


def test_add_message():
    ctx = ContextManager()
    ctx.add_message("user", "Hello")
    ctx.add_message("assistant", "Hi there!")
    
    assert len(ctx.messages) == 2
    assert ctx.messages[0].role == "user"
    assert ctx.messages[1].role == "assistant"


def test_build_messages():
    ctx = ContextManager()
    ctx.add_message("user", "Hello")
    
    messages = ctx.build_messages()
    assert len(messages) == 2  # system + user
    assert messages[0]["role"] == "system"


def test_add_file():
    ctx = ContextManager()
    ctx.add_file("/path/to/file.py", "print('hello')")
    
    assert "/path/to/file.py" in ctx.files
    assert ctx.files["/path/to/file.py"].content == "print('hello')"


def test_token_counting():
    ctx = ContextManager()
    ctx.add_message("user", "Hello world")
    
    count = ctx.count_tokens()
    assert count > 0
```

**Step 2: Run test to verify it fails**

Run: `mkdir -p tests/agent && touch tests/agent/__init__.py`
Run: `pytest tests/agent/test_context.py -v`
Expected: FAIL

**Step 3: Create agent/__init__.py**

```python
"""Agent core module"""

from codeflow.agent.context import ContextManager
from codeflow.agent.core import Agent

__all__ = ["ContextManager", "Agent"]
```

**Step 4: Create context.py**

```python
"""Context management for conversation history and files"""

from dataclasses import dataclass, field
from typing import Optional
import tiktoken


@dataclass
class Message:
    """A single message in the conversation"""
    role: str
    content: str


@dataclass
class FileContext:
    """Context for a loaded file"""
    path: str
    content: str
    last_modified: float = 0.0
    
    def to_context_string(self) -> str:
        return f"--- {self.path} ---\n{self.content}\n--- end ---"


class ContextManager:
    """Manages conversation context and loaded files"""
    
    SYSTEM_PROMPT = """You are CodeFlow, an AI coding assistant. You help users with software development tasks including:
- Reading, writing, and editing code
- Executing shell commands
- Answering questions about codebases
- Debugging and fixing issues

Always use the appropriate tools to accomplish tasks. Be concise and helpful."""
    
    def __init__(self, max_tokens: int = 100000):
        self.messages: list[Message] = []
        self.files: dict[str, FileContext] = {}
        self.max_tokens = max_tokens
        self._encoder = tiktoken.get_encoding("cl100k_base")
    
    def add_message(self, role: str, content: str):
        """Add a message to the conversation"""
        self.messages.append(Message(role=role, content=content))
    
    def add_file(self, path: str, content: str, last_modified: float = 0.0):
        """Add a file to the context"""
        import time
        self.files[path] = FileContext(
            path=path,
            content=content,
            last_modified=last_modified or time.time()
        )
    
    def remove_file(self, path: str):
        """Remove a file from context"""
        self.files.pop(path, None)
    
    def clear(self):
        """Clear all messages and files"""
        self.messages.clear()
        self.files.clear()
    
    def count_tokens(self) -> int:
        """Count total tokens in context"""
        total = 0
        
        # Count system prompt
        total += len(self._encoder.encode(self.SYSTEM_PROMPT))
        
        # Count messages
        for msg in self.messages:
            total += len(self._encoder.encode(msg.role))
            total += len(self._encoder.encode(msg.content))
        
        # Count files
        for file_ctx in self.files.values():
            total += len(self._encoder.encode(file_ctx.to_context_string()))
        
        return total
    
    def build_messages(self) -> list[dict]:
        """Build messages list for API call"""
        result = [{"role": "system", "content": self.SYSTEM_PROMPT}]
        
        # Add file context if any
        if self.files:
            file_context = "\n\n".join(f.to_context_string() for f in self.files.values())
            result.append({
                "role": "system",
                "content": f"Loaded files:\n{file_context}"
            })
        
        # Add conversation messages
        for msg in self.messages:
            result.append({"role": msg.role, "content": msg.content})
        
        return result
    
    def should_compress(self) -> bool:
        """Check if context should be compressed"""
        return self.count_tokens() > self.max_tokens * 0.9
    
    def compress(self, summary: str):
        """Compress old messages into a summary"""
        # Keep only recent messages, summarize older ones
        keep_count = min(10, len(self.messages))
        
        if len(self.messages) > keep_count:
            old_messages = self.messages[:-keep_count]
            self.messages = [
                Message(role="system", content=f"Previous conversation summary: {summary}"),
                *self.messages[-keep_count:]
            ]
```

**Step 5: Run test to verify it passes**

Run: `pytest tests/agent/test_context.py -v`
Expected: PASS

**Step 6: Commit**

```bash
git add codeflow/agent/ tests/agent/
git commit -m "feat: add context manager with token counting"
```

---

### Task 8: Agent Core

**Files:**
- Create: `codeflow/agent/core.py`
- Create: `tests/agent/test_core.py`

**Step 1: Write failing test for agent**

Create: `tests/agent/test_core.py`

```python
import pytest
from unittest.mock import AsyncMock, MagicMock
from codeflow.agent.core import Agent
from codeflow.agent.context import ContextManager
from codeflow.tools.registry import ToolRegistry


@pytest.mark.asyncio
async def test_agent_process_message():
    # Mock model client
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        yield StreamChunk(content="Hello!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    # Create agent
    agent = Agent(model_client=mock_client)
    
    # Process message
    async for _ in agent.process("Hi"):
        pass
    
    assert len(agent.context.messages) == 2  # user + assistant


@pytest.mark.asyncio
async def test_agent_tool_call():
    from codeflow.tools.base import BaseTool
    
    class MockTool(BaseTool):
        name = "test_tool"
        description = "Test"
        parameters = {"type": "object", "properties": {}}
        
        async def execute(self):
            return "tool result"
    
    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    
    call_count = 0
    
    async def mock_stream(*args, **kwargs):
        from codeflow.model.client import StreamChunk
        nonlocal call_count
        if call_count == 0:
            call_count += 1
            yield StreamChunk(tool_call={"id": "1", "name": "test_tool", "arguments": "{}"})
        else:
            yield StreamChunk(content="Done!", finish_reason="stop")
    
    mock_client.stream = mock_stream
    
    agent = Agent(model_client=mock_client)
    agent.tools.register(MockTool())
    
    async for _ in agent.process("Do something"):
        pass
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/agent/test_core.py -v`
Expected: FAIL

**Step 3: Create core.py**

```python
"""Agent core - main orchestration logic"""

import json
from typing import AsyncIterator, Optional, Callable
from codeflow.agent.context import ContextManager
from codeflow.model.client import OpenAIClient, StreamChunk
from codeflow.tools.registry import ToolRegistry


class Agent:
    """Main agent orchestrating LLM, tools, and context"""
    
    def __init__(
        self,
        model_client: OpenAIClient,
        context: Optional[ContextManager] = None,
        tools: Optional[ToolRegistry] = None,
        on_stream: Optional[Callable[[str], None]] = None,
        on_tool_call: Optional[Callable[[str, dict], None]] = None,
    ):
        self.model_client = model_client
        self.context = context or ContextManager()
        self.tools = tools or ToolRegistry()
        self.on_stream = on_stream
        self.on_tool_call = on_tool_call
    
    async def process(self, user_input: str) -> AsyncIterator[StreamChunk]:
        """Process a user message and yield response chunks"""
        self.context.add_message("user", user_input)
        
        while True:
            messages = self.context.build_messages()
            tool_specs = self.tools.to_openai_tools() if self.tools.list_names() else None
            
            current_tool_call = None
            tool_call_buffer = ""
            
            async for chunk in self.model_client.stream(messages, tools=tool_specs):
                # Stream content
                if chunk.content:
                    if self.on_stream:
                        self.on_stream(chunk.content)
                    yield chunk
                
                # Handle tool calls
                if chunk.tool_call:
                    if chunk.tool_call.get("id"):
                        # New tool call
                        current_tool_call = chunk.tool_call
                        tool_call_buffer = chunk.tool_call.get("arguments", "")
                    elif current_tool_call:
                        # Continuation of tool call
                        tool_call_buffer += chunk.tool_call.get("arguments", "")
                
                if chunk.finish_reason == "tool_calls" and current_tool_call:
                    # Execute tool
                    current_tool_call["arguments"] = tool_call_buffer
                    result = await self._execute_tool(current_tool_call)
                    
                    # Add to context and continue
                    self.context.add_message("assistant", f"[tool call: {current_tool_call['name']}]")
                    self.context.add_message("tool", result)
                    break
            else:
                # No tool call, we're done
                if chunk and chunk.content:
                    self.context.add_message("assistant", chunk.content)
                break
    
    async def _execute_tool(self, tool_call: dict) -> str:
        """Execute a tool call and return result"""
        name = tool_call.get("name")
        args_str = tool_call.get("arguments", "{}")
        
        try:
            args = json.loads(args_str) if args_str else {}
        except json.JSONDecodeError:
            return f"Error: Invalid JSON arguments: {args_str}"
        
        tool = self.tools.get(name)
        if not tool:
            return f"Error: Unknown tool: {name}"
        
        if self.on_tool_call:
            self.on_tool_call(name, args)
        
        result = await tool.execute(**args)
        return result
    
    async def run_task(self, user_input: str) -> str:
        """Run a task and return final response"""
        full_response = []
        async for chunk in self.process(user_input):
            if chunk.content:
                full_response.append(chunk.content)
        return "".join(full_response)
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/agent/test_core.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add codeflow/agent/core.py tests/agent/test_core.py
git commit -m "feat: add agent core with tool calling support"
```

---

## Phase 5: TUI Layer

### Task 9: Basic Textual App

**Files:**
- Create: `codeflow/tui/__init__.py`
- Create: `codeflow/tui/app.py`
- Create: `codeflow/tui/widgets/chat.py`

**Step 1: Create tui/__init__.py**

```python
"""TUI layer using Textual"""

from codeflow.tui.app import CodeFlowApp

__all__ = ["CodeFlowApp"]
```

**Step 2: Create app.py with basic structure**

```python
"""Main TUI application"""

from textual.app import App
from textual.widgets import Header, Footer, Static
from textual.containers import Container
from textual.binding import Binding


class CodeFlowApp(App):
    """CodeFlow TUI Application"""
    
    CSS = """
    Screen {
        layout: vertical;
    }
    
    #main-container {
        layout: grid;
        grid-size: 2 2;
        grid-columns: 1fr 1fr;
        grid-rows: 1fr 1fr;
    }
    
    .panel {
        border: solid green;
        padding: 1;
    }
    """
    
    BINDINGS = [
        Binding("m", "select_model", "Model"),
        Binding("s", "manage_skills", "Skills"),
        Binding("c", "clear_context", "Clear"),
        Binding("q", "quit", "Quit"),
    ]
    
    def __init__(self):
        super().__init__()
        self.model_client = None
        self.agent = None
    
    def compose(self):
        yield Header()
        with Container(id="main-container"):
            yield Static("Chat Panel", id="chat-panel", classes="panel")
            yield Static("Progress Panel", id="progress-panel", classes="panel")
            yield Static("Preview Panel", id="preview-panel", classes="panel")
            yield Static("Control Panel", id="control-panel", classes="panel")
        yield Footer()
    
    def action_select_model(self):
        self.push_screen("model-select")
    
    def action_manage_skills(self):
        self.notify("Skills management not implemented yet")
    
    def action_clear_context(self):
        if self.agent:
            self.agent.context.clear()
            self.notify("Context cleared")
```

**Step 3: Verify app runs**

Run: `python3 -m codeflow` (will show basic TUI)
Expected: Basic TUI window displays

**Step 4: Commit**

```bash
git add codeflow/tui/
git commit -m "feat: add basic Textual TUI structure"
```

---

### Task 10: Chat Widget

**Files:**
- Create: `codeflow/tui/widgets/__init__.py`
- Create: `codeflow/tui/widgets/chat.py`
- Create: `codeflow/tui/widgets/input.py`

**Step 1: Create widgets/__init__.py**

```python
"""Custom TUI widgets"""

from codeflow.tui.widgets.chat import ChatWidget
from codeflow.tui.widgets.input import InputWidget

__all__ = ["ChatWidget", "InputWidget"]
```

**Step 2: Create chat.py**

```python
"""Chat display widget"""

from textual.widgets import Static, RichLog
from textual.containers import ScrollableContainer
from rich.text import Text
from rich.markdown import Markdown


class MessageWidget(Static):
    """A single message in the chat"""
    
    def __init__(self, role: str, content: str, **kwargs):
        super().__init__(**kwargs)
        self.role = role
        self.content = content
    
    def compose(self):
        role_icons = {"user": "👤", "assistant": "🤖", "system": "⚙️", "tool": "🔧"}
        icon = role_icons.get(self.role, "•")
        
        header = Text(f"{icon} {self.role.capitalize()}", style="bold")
        yield Static(header)
        yield Static(Markdown(self.content))


class ChatWidget(ScrollableContainer):
    """Chat history display"""
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._messages: list[tuple[str, str]] = []
    
    def add_message(self, role: str, content: str):
        """Add a message to the chat"""
        self._messages.append((role, content))
        msg_widget = MessageWidget(role, content)
        self.mount(msg_widget)
        self.scroll_end(animate=False)
    
    def clear(self):
        """Clear all messages"""
        self._messages.clear()
        for child in list(self.children):
            child.remove()
```

**Step 3: Create input.py**

```python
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
    
    class Submitted(Message):
        """Posted when user submits input"""
        def __init__(self, text: str):
            super().__init__()
            self.text = text
    
    def on_submit(self, event: Input.Submitted):
        """Handle submit"""
        if self.value.strip():
            self.post_message(self.Submitted(self.value))
            self.value = ""
```

**Step 4: Update app.py to use widgets**

Update `codeflow/tui/app.py`:

```python
from codeflow.tui.widgets.chat import ChatWidget
from codeflow.tui.widgets.input import UserInput

# In compose():
yield ChatWidget(id="chat-panel", classes="panel")
# At the end, before Footer():
yield UserInput(placeholder="Type a message...")
```

**Step 5: Commit**

```bash
git add codeflow/tui/widgets/
git commit -m "feat: add chat and input widgets"
```

---

## Phase 6: Integration

### Task 11: Wire Everything Together

**Files:**
- Modify: `codeflow/tui/app.py`
- Create: `codeflow/tui/screens/model_select.py`

**Step 1: Create model selection screen**

Create: `codeflow/tui/screens/__init__.py`

```python
"""TUI screens"""

from codeflow.tui.screens.model_select import ModelSelectScreen

__all__ = ["ModelSelectScreen"]
```

Create: `codeflow/tui/screens/model_select.py`

```python
"""Model selection screen"""

from textual.screen import Screen
from textual.widgets import Static, Button, ListView, ListItem, Label
from textual.containers import Container
from textual.reactive import reactive


class ModelSelectScreen(Screen):
    """Screen for selecting model"""
    
    CSS = """
    ModelSelectScreen {
        align: center middle;
    }
    
    #dialog {
        width: 60;
        height: 20;
        border: thick green;
        padding: 1;
    }
    
    Button {
        margin-top: 1;
    }
    """
    
    models = reactive([])
    
    def __init__(self, model_client, **kwargs):
        super().__init__(**kwargs)
        self.model_client = model_client
    
    def compose(self):
        with Container(id="dialog"):
            yield Static("Select Model", classes="title")
            yield ListView(id="model-list")
            yield Button("Cancel", variant="error", id="cancel")
    
    async def on_mount(self):
        """Load models on mount"""
        try:
            models = await self.model_client.list_models()
            self.models = models
            
            list_view = self.query_one("#model-list", ListView)
            for model in models:
                list_view.mount(ListItem(Label(model.id)))
        except Exception as e:
            self.notify(f"Error loading models: {e}", severity="error")
    
    def on_list_view_selected(self, event: ListView.Selected):
        """Handle model selection"""
        idx = event.list_view.index
        if idx is not None and idx < len(self.models):
            selected = self.models[idx]
            self.model_client.current_model = selected.id
            self.notify(f"Selected: {selected.id}")
            self.dismiss()
    
    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "cancel":
            self.dismiss()
```

**Step 2: Update app.py to initialize agent**

```python
# Add to imports
from codeflow.model.client import OpenAIClient
from codeflow.agent.core import Agent
from codeflow.agent.context import ContextManager
from codeflow.tools.registry import ToolRegistry
from codeflow.tools.file_ops import FileReadTool, FileWriteTool
from codeflow.tools.shell import ShellExecTool
from codeflow.config import load_settings
from codeflow.tui.screens.model_select import ModelSelectScreen

# Update CodeFlowApp class:
class CodeFlowApp(App):
    # ... existing code ...
    
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.model_client = OpenAIClient(
            base_url=self.settings.model.base_url,
            api_key=self.settings.model.api_key
        )
        self.model_client.current_model = self.settings.model.current_model
        
        # Initialize tools
        self.tools = ToolRegistry()
        self.tools.register(FileReadTool())
        self.tools.register(FileWriteTool())
        self.tools.register(ShellExecTool(
            timeout=self.settings.tools.shell.timeout,
            blocked_commands=self.settings.tools.shell.blocked_commands
        ))
        
        # Initialize agent
        self.agent = Agent(
            model_client=self.model_client,
            tools=self.tools,
            on_stream=self._on_stream,
            on_tool_call=self._on_tool_call
        )
    
    def _on_stream(self, content: str):
        """Handle streaming content"""
        chat = self.query_one("#chat-panel", ChatWidget)
        # Update last assistant message or add new
    
    def _on_tool_call(self, name: str, args: dict):
        """Handle tool call"""
        self.notify(f"Tool: {name}")
    
    async def on_user_input_submitted(self, event: UserInput.Submitted):
        """Handle user input"""
        chat = self.query_one("#chat-panel", ChatWidget)
        chat.add_message("user", event.text)
        
        if not self.model_client.current_model:
            self.notify("Please select a model first (M)", severity="warning")
            return
        
        # Process with agent
        chat.add_message("assistant", "")
        async for chunk in self.agent.process(event.text):
            if chunk.content:
                # Update last message
                pass
```

**Step 3: Commit**

```bash
git add codeflow/tui/
git commit -m "feat: integrate all components in TUI app"
```

---

### Task 12: Final Polish and Testing

**Step 1: Run all tests**

Run: `pytest tests/ -v`
Expected: All tests pass

**Step 2: Run the application**

Run: `python3 -m codeflow`
Expected: TUI starts with all panels

**Step 3: Final commit**

```bash
git add .
git commit -m "feat: complete CodeFlow v0.1.0"
```

---

## Future Tasks (P2)

- Skill plugin system with YAML configuration
- SubAgent parallel execution
- Preview panel for file viewing
- Session history persistence
- Context auto-compression with LLM summarization
- Web fetch tool
- More sophisticated UI with syntax highlighting

---

**Plan complete. Two execution options:**

1. **Subagent-Driven (this session)** - I dispatch fresh subagent per task, review between tasks, fast iteration

2. **Parallel Session (separate)** - Open new session with executing-plans, batch execution with checkpoints

**Which approach?**
