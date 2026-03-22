"""Settings management with YAML and environment variable support"""

import os
import re
from pathlib import Path
from typing import Optional
import yaml
from pydantic import BaseModel, Field


class ModelSettings(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = Field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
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
