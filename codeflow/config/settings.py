"""Settings management with YAML and environment variable support"""

import copy
import os
import re
from pathlib import Path
from typing import Optional
import yaml
from pydantic import BaseModel, Field


# Model context window limits (tokens)
# Excludes small models (7B/13B etc.)
MODEL_CONTEXT_LIMITS = {
    # OpenAI
    "gpt-4o": 128000,
    "gpt-4o-mini": 128000,
    "gpt-4-turbo": 128000,
    "gpt-4-turbo-preview": 128000,
    "gpt-4": 8192,
    "gpt-4-32k": 32768,
    "gpt-3.5-turbo": 16385,
    "gpt-3.5-turbo-16k": 16385,
    "o1-preview": 128000,
    "o1-mini": 128000,
    "o3-mini": 200000,
    
    # Anthropic
    "claude-3-5-sonnet-latest": 200000,
    "claude-3-5-sonnet-20241022": 200000,
    "claude-3-5-sonnet-20240620": 200000,
    "claude-3-opus-latest": 200000,
    "claude-3-opus-20240229": 200000,
    "claude-3-5-haiku-latest": 200000,
    "claude-3-5-haiku-20241022": 200000,
    "claude-3-haiku-20240307": 200000,
    "claude-3-sonnet-20240229": 200000,
    
    # DeepSeek
    "deepseek-chat": 64000,
    "deepseek-reasoner": 64000,
    "deepseek-coder": 64000,
    
    # Google Gemini
    "gemini-1.5-pro": 2000000,
    "gemini-1.5-pro-latest": 2000000,
    "gemini-1.5-flash": 1000000,
    "gemini-1.5-flash-latest": 1000000,
    "gemini-2.0-flash-exp": 1000000,
    "gemini-2.0-flash-thinking-exp": 1000000,
    "gemini-exp-1206": 2000000,
    "gemini-1.0-pro": 32000,
    
    # Alibaba Qwen
    "qwen-max": 32000,
    "qwen-max-latest": 32000,
    "qwen-plus": 32000,
    "qwen-plus-latest": 32000,
    "qwen-turbo": 32000,
    "qwen-turbo-latest": 32000,
    "qwen-coder-plus": 32000,
    "qwen-coder-plus-latest": 32000,
    "qwen2.5-72b-instruct": 32000,
    "qwen2.5-32b-instruct": 32000,
    
    # Moonshot
    "moonshot-v1-128k": 128000,
    "moonshot-v1-32k": 32000,
    "moonshot-v1-8k": 8000,
    
    # 01.AI
    "yi-large": 32000,
    "yi-medium": 16000,
    "yi-large-turbo": 32000,
    
    # Mistral
    "mistral-large-latest": 128000,
    "mistral-medium-latest": 32000,
    "mistral-small-latest": 32000,
    "codestral-latest": 32000,
    "pixtral-large-latest": 128000,
    
    # Cohere
    "command-r-plus": 128000,
    "command-r": 128000,
    
    # AI21
    "jamba-1.5-large": 256000,
    "jamba-1.5-mini": 256000,
    
    # Perplexity
    "sonar-reasoning-pro": 128000,
    "sonar-reasoning": 128000,
    "sonar-pro": 200000,
    "sonar": 128000,
    
    # Zhipu AI (智谱)
    "glm-4": 128000,
    "glm-4-plus": 128000,
    "glm-4-long": 1000000,
    "glm-4-flash": 128000,
    "glm-4-air": 128000,
    "glm-4-airx": 128000,
    "glm-4-9b": 128000,
    "glm-4v": 8000,
    "glm-4v-plus": 8000,
    "glm-4.5": 128000,
    "glm-4.5-air": 128000,
    "glm-4.6": 200000,
    "glm-4.7": 200000,
    "glm-4.7-flash": 128000,
    "glm-5": 200000,
    "glm-5-turbo": 200000,
    "chatglm3-6b": 32000,
    
    # MiniMax
    "abab6.5": 200000,
    "abab6.5s": 200000,
    "abab6.5t": 200000,
    "abab5.5": 16000,
    "abab5.5s": 16000,
    "minimax-m1": 1000000,
    "minimax-m2.5": 1000000,
    
    # Stepfun (阶跃星辰)
    "step-1-8k": 8000,
    "step-1-32k": 32000,
    "step-1-256k": 256000,
    "step-2-mini": 32000,
    "step-2-16k": 16000,
    "step-2-32k": 32000,
    "step-2-200k": 200000,
    "step-3": 64000,
    "step-3-32k": 32000,
    "step-3-200k": 200000,
    "step-3.5-flash": 256000,
    
    # Baichuan (百川)
    "baichuan2-turbo": 32000,
    "baichuan2-turbo-192k": 192000,
    "baichuan3": 32000,
    "baichuan4": 32000,
    
    # Xunfei Spark (讯飞星火)
    "spark-v4.0": 8000,
    "spark-v3.5": 8000,
    "spark-v3.0": 8000,
    "spark-v2.0": 8000,
    "spark-v1.5": 8000,
    "spark-pro": 8000,
    "spark-pro-128k": 128000,
    "spark-max": 32000,
    "spark-max-32k": 32000,
    
    # Baidu ERNIE (文心)
    "ernie-4.0": 8000,
    "ernie-4.0-turbo": 8000,
    "ernie-3.5": 8000,
    "ernie-3.5-128k": 128000,
    "ernie-speed": 128000,
    "ernie-speed-128k": 128000,
    "ernie-lite": 8000,
    "ernie-tiny": 8000,
    
    # SenseChat (商汤)
    "sensechat-5": 32000,
    "sensechat-4": 8000,
    "sensechat": 8000,
    "sensechat-32k": 32000,
    "sensechat-128k": 128000,
    
    # Hunyuan (腾讯混元)
    "hunyuan-pro": 32000,
    "hunyuan-standard": 32000,
    "hunyuan-lite": 8000,
    "hunyuan-turbo": 32000,
    "hunyuan-turbo-vision": 8000,
    "hunyuan-code": 8000,
    "hunyuan-role": 8000,
    "hunyuan-functioncall": 32000,
}


def get_model_context_limit(model_id: str, default: int = 100000) -> int:
    """Get context window limit for a specific model
    
    Args:
        model_id: The model identifier (e.g., "gpt-4o", "claude-3-5-sonnet-latest")
                 Can also be in format "provider/model-id" (e.g., "openai/gpt-4o")
        default: Default limit if model not found in mapping
        
    Returns:
        Context window size in tokens
    """
    # Try exact match first
    if model_id in MODEL_CONTEXT_LIMITS:
        return MODEL_CONTEXT_LIMITS[model_id]
    
    # Extract model name from "provider/model-id" format
    # e.g., "openai/gpt-4o" -> "gpt-4o", "siliconflow/deepseek-chat" -> "deepseek-chat"
    actual_model = model_id.split("/")[-1] if "/" in model_id else model_id
    
    # Try exact match with extracted model name
    if actual_model in MODEL_CONTEXT_LIMITS:
        return MODEL_CONTEXT_LIMITS[actual_model]
    
    # Try prefix match (for dated versions like gpt-4o-2024-08-06)
    for key, limit in sorted(MODEL_CONTEXT_LIMITS.items(), key=lambda x: -len(x[0])):
        if actual_model.startswith(key):
            return limit
    
    return default


class ModelSettings(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = Field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
    current_model: str = ""
    # Extra request parameters forwarded to /chat/completions (e.g. temperature,
    # top_p, max_tokens, stop, presence_penalty). Reserved core fields
    # (model, messages, stream, tools) are ignored.
    request_params: dict = Field(default_factory=dict)


class AgentSettings(BaseModel):
    max_context_tokens: int = 100000
    auto_compress: bool = True
    require_tool_confirm: bool = False
    # Context compression settings (OpenCode/Claude Code style)
    compress_threshold: float = 0.85  # Trigger compression at 85%
    warn_threshold: float = 0.80  # Warn user at 80%
    prune_protect_tokens: int = 40000  # Protect last 40k tokens of tool outputs
    prune_minimum_tokens: int = 20000  # Only prune if >20k tokens prunable
    compress_max_retries: int = 3  # Retry compression on failure
    compress_add_continue: bool = True  # Add "continue" prompt after compression


class RetrySettings(BaseModel):
    """Retry configuration for API calls"""
    max_attempts: int = 5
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
    default_timeout_ms: int = 300000
    # Pi-style default: a small productive guardrail set. "strict" restores
    # read-before-write and mtime checks for users who want stronger checks.
    security_level: str = "simple"
    # Keep tools in the workspace by default. Advanced escape policies can be
    # layered later through hooks/extensions instead of broad core prompts.
    allow_workspace_escape: bool = False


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

    def get_max_context_tokens(self) -> int:
        """Get max context tokens for current model
        
        Returns model-specific limit from MODEL_CONTEXT_LIMITS if available,
        otherwise falls back to agent.max_context_tokens
        """
        if self.model.current_model:
            model_limit = get_model_context_limit(
                self.model.current_model, 
                default=self.agent.max_context_tokens
            )
            return model_limit
        return self.agent.max_context_tokens


DEFAULT_CONFIG = """# CodeFlow Configuration
model:
  base_url: https://api.openai.com/v1
  api_key: ${OPENAI_API_KEY}
  current_model: ""
  # Extra parameters forwarded to /chat/completions (optional)
  # request_params:
  #   temperature: 0
  #   max_tokens: 8192

agent:
  # Fallback max context tokens when model is not in built-in mapping
  # Most mainstream models have auto-detected limits from MODEL_CONTEXT_LIMITS
  max_context_tokens: 100000
  auto_compress: true
  require_tool_confirm: false

tools:
  # Lightweight default safety. Use "strict" to require Read before editing
  # existing files and reject writes after external file changes.
  security_level: simple
  # Keep file/search tools inside the current workspace by default.
  allow_workspace_escape: false
  # Default guard for individual tool calls, in milliseconds.
  default_timeout_ms: 300000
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
  max_attempts: 5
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
        def _replace(m):
            var_name = m.group(1)
            env_value = os.environ.get(var_name)
            if env_value is None:
                import warnings
                warnings.warn(
                    f"Environment variable ${{{var_name}}} is not set, using empty string",
                    stacklevel=2,
                )
                return ""
            return env_value
        return re.sub(pattern, _replace, value)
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
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _mask_api_keys(data):
    if isinstance(data, dict):
        return {k: ("${OPENAI_API_KEY}" if k == "api_key" and isinstance(v, str) and v and not v.startswith("${") else _mask_api_keys(v)) for k, v in data.items()}
    elif isinstance(data, list):
        return [_mask_api_keys(item) for item in data]
    return data


def save_settings(settings: Settings, config_path: Optional[Path] = None) -> None:
    from codeflow.config.paths import get_global_config_path

    if config_path is None:
        config_path = get_global_config_path()

    config_path.parent.mkdir(parents=True, exist_ok=True)

    data = _mask_api_keys(settings.model_dump())

    content = yaml.dump(data, default_flow_style=False, sort_keys=False)
    config_path.write_text(content)
