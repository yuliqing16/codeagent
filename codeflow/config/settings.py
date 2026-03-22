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


class RetrySettings(BaseModel):
    """Retry configuration for API calls"""
    max_attempts: int = 10
    initial_wait: float = 1.0
    max_wait: float = 60.0
    jitter: float = 5.0
    retry_on_timeout: bool = True
    retry_on_429: bool = True
    retry_on_5xx: bool = True
    retry_on_network: bool = True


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
    retry: RetrySettings = Field(default_factory=RetrySettings)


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

retry:
  max_attempts: 10
  initial_wait: 1.0
  max_wait: 60.0
  jitter: 5.0
  retry_on_timeout: true
  retry_on_429: true
  retry_on_5xx: true
  retry_on_network: true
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
    """Load settings from file, with fallback to defaults
    
    Priority (later overrides earlier):
    1. Defaults
    2. Global config: ~/.codeflow/config.yaml
    3. Project config: ./.codeflow/config.yaml
    4. Explicit config_path (if provided)
    """
    from codeflow.config.paths import get_global_config_path, get_project_config_path
    
    data = {}
    
    # Load global config first
    global_path = get_global_config_path()
    if global_path.exists():
        content = global_path.read_text()
        global_data = yaml.safe_load(content) or {}
        data = _deep_merge(data, _expand_env_vars(global_data))
    
    # Then project config (overrides global)
    project_path = get_project_config_path()
    if project_path.exists():
        content = project_path.read_text()
        project_data = yaml.safe_load(content) or {}
        data = _deep_merge(data, _expand_env_vars(project_data))
    
    # Finally explicit path (overrides all)
    if config_path and Path(config_path).exists():
        content = Path(config_path).read_text()
        explicit_data = yaml.safe_load(content) or {}
        data = _deep_merge(data, _expand_env_vars(explicit_data))
    
    if data:
        return Settings(**data)
    return Settings()


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge two dictionaries, with override taking precedence"""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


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
