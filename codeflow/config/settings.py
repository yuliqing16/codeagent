"""Settings management with YAML and environment variable support"""

import copy
import os
import re
import tomllib
from pathlib import Path
from typing import Literal, Optional
import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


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


def get_model_context_limit(model_id: str, default: int = 200000) -> int:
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


class ModelEndpointSettings(BaseModel):
    """Configuration for one OpenAI-compatible model endpoint."""

    id: str = "default"
    name: str = "Default"
    base_url: str = "https://api.openai.com/v1"
    api_key: str = Field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
    protocol: Literal["chat", "responses"] = "chat"
    default_model: str = ""
    enabled: bool = True
    request_params: dict = Field(default_factory=dict)
    selected_models: list[str] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _clean_id(cls, value: str) -> str:
        value = (value or "default").strip().lower()
        value = re.sub(r"[^a-z0-9_.-]+", "-", value).strip("-")
        return value or "default"

    @field_validator("base_url")
    @classmethod
    def _clean_base_url(cls, value: str) -> str:
        return (value or "").strip().rstrip("/")

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return (value or "").strip() or "Default"


class ModelSettings(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = Field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
    current_model: str = ""
    # Extra request parameters forwarded to /chat/completions (e.g. temperature,
    # top_p, max_tokens, stop, presence_penalty). Reserved core fields
    # (model, messages, stream, tools) are ignored.
    request_params: dict = Field(default_factory=dict)
    current_endpoint: str = "default"
    endpoints: list[ModelEndpointSettings] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize_endpoint_tables(cls, data):
        """Accept TOML keyed endpoint tables as endpoint records."""
        if not isinstance(data, dict):
            return data
        endpoints = data.get("endpoints")
        if not isinstance(endpoints, dict):
            return data

        normalized: list[dict] = []
        for endpoint_id, endpoint_data in endpoints.items():
            if not isinstance(endpoint_data, dict):
                continue
            item = dict(endpoint_data)
            item.setdefault("id", str(endpoint_id))
            normalized.append(item)

        data = dict(data)
        data["endpoints"] = normalized
        return data

    @staticmethod
    def _is_placeholder_default_endpoint(endpoint: ModelEndpointSettings) -> bool:
        return (
            endpoint.id == "default"
            and endpoint.base_url in {"", "https://api.openai.com/v1"}
            and not endpoint.api_key
            and not endpoint.default_model
            and not endpoint.request_params
        )

    @model_validator(mode="after")
    def _ensure_endpoint_list(self):
        self.ensure_endpoint_list()
        self.sync_active_endpoint()
        return self

    def ensure_endpoint_list(self) -> None:
        """Ensure endpoint records exist without losing legacy single-endpoint values."""
        if not self.endpoints:
            self.endpoints = [
                ModelEndpointSettings(
                    id=self.current_endpoint or "default",
                    name="Default",
                    base_url=self.base_url,
                    api_key=self.api_key,
                    protocol="chat",
                    default_model=self.current_model,
                    enabled=True,
                    request_params=dict(self.request_params or {}),
                )
            ]
        else:
            for index, endpoint in enumerate(self.endpoints):
                if not self._is_placeholder_default_endpoint(endpoint):
                    continue
                self.endpoints[index] = endpoint.model_copy(
                    update={
                        "base_url": self.base_url,
                        "api_key": self.api_key,
                        "default_model": self.current_model,
                        "request_params": dict(self.request_params or {}),
                    }
                )
                break

        seen: set[str] = set()
        unique: list[ModelEndpointSettings] = []
        for index, endpoint in enumerate(self.endpoints):
            endpoint_id = endpoint.id or f"endpoint-{index + 1}"
            if endpoint_id in seen:
                suffix = 2
                base = endpoint_id
                while f"{base}-{suffix}" in seen:
                    suffix += 1
                endpoint = endpoint.model_copy(update={"id": f"{base}-{suffix}"})
            seen.add(endpoint.id)
            unique.append(endpoint)
        self.endpoints = unique

    def _sync_model_reference_endpoint(self) -> tuple[Optional[str], str]:
        model_endpoint_id, raw_model = self.split_model_reference(self.current_model)
        model_endpoint = self.endpoint_by_id(model_endpoint_id) if model_endpoint_id else None
        if model_endpoint is not None and model_endpoint.enabled:
            self.current_endpoint = model_endpoint_id
            if raw_model:
                model_endpoint.default_model = raw_model
        return model_endpoint_id, raw_model

    def sync_active_endpoint(self) -> None:
        self.ensure_endpoint_list()
        model_endpoint_id, _raw_model = self._sync_model_reference_endpoint()
        active = self.endpoint_by_id(self.current_endpoint)
        enabled = next((endpoint for endpoint in self.endpoints if endpoint.enabled), None)
        if active is None or (active.enabled is False and enabled is not None):
            active = enabled or (self.endpoints[0] if self.endpoints else None)
            self.current_endpoint = active.id if active else "default"
            if active is not None and active.default_model and (
                model_endpoint_id or not self.current_model
            ):
                self.current_model = self.model_reference(active.id, active.default_model)
            elif model_endpoint_id:
                self.current_model = ""

        if active is not None:
            self.base_url = active.base_url
            self.api_key = active.api_key
            if not self.current_model and active.default_model:
                self.current_model = active.default_model

    @staticmethod
    def model_reference(endpoint_id: str, model_id: str) -> str:
        model_id = (model_id or "").strip()
        endpoint_id = (endpoint_id or "").strip()
        if not model_id:
            return ""
        if endpoint_id and not model_id.startswith(f"{endpoint_id}/"):
            return f"{endpoint_id}/{model_id}"
        return model_id

    def split_model_reference(self, model_id: str) -> tuple[Optional[str], str]:
        if "/" not in (model_id or ""):
            return None, model_id or ""
        endpoint_id, raw_model = model_id.split("/", 1)
        if self.endpoint_by_id(endpoint_id) is None:
            return None, model_id
        return endpoint_id, raw_model

    def endpoint_by_id(self, endpoint_id: str) -> Optional[ModelEndpointSettings]:
        return next((endpoint for endpoint in self.endpoints if endpoint.id == endpoint_id), None)

    def enabled_endpoints(self) -> list[ModelEndpointSettings]:
        return [endpoint for endpoint in self.endpoints if endpoint.enabled]

    def active_endpoint(self) -> Optional[ModelEndpointSettings]:
        active = self.endpoint_by_id(self.current_endpoint)
        if active is not None and (active.enabled or not self.enabled_endpoints()):
            return active
        enabled = next((endpoint for endpoint in self.endpoints if endpoint.enabled), None)
        return enabled or (self.endpoints[0] if self.endpoints else None)

    def set_current_model(self, model_id: str) -> None:
        endpoint_id, raw_model = self.split_model_reference(model_id)
        if endpoint_id:
            endpoint = self.endpoint_by_id(endpoint_id)
            if endpoint is not None and (endpoint.enabled or not self.enabled_endpoints()):
                self.current_endpoint = endpoint_id
            else:
                self.sync_active_endpoint()
                return
        active = self.active_endpoint()
        if active is not None and raw_model:
            active.default_model = raw_model
        self.current_model = model_id
        self.sync_active_endpoint()

    def upsert_endpoint(self, endpoint: ModelEndpointSettings) -> None:
        for index, existing in enumerate(self.endpoints):
            if existing.id == endpoint.id:
                self.endpoints[index] = endpoint
                break
        else:
            self.endpoints.append(endpoint)
        if not self.current_endpoint:
            self.current_endpoint = endpoint.id
        if self.current_endpoint == endpoint.id:
            self.sync_active_endpoint()


class AgentSettings(BaseModel):
    max_context_tokens: int | None = None
    auto_compress: bool = True
    require_tool_confirm: bool = False
    # Context compression settings (OpenCode/Claude Code style)
    compress_threshold: float = 0.92  # Trigger compression at 92%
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
    max_threads: int = 6
    max_depth: int = 1
    default_timeout: int = 1800
    default_max_turns: int = 50


class AgentRoleEntry(BaseModel):
    """A single agent role configuration (replaces agents/*.toml files)."""
    name: str
    description: str = ""
    instructions: str = ""
    model: str | None = None
    tools: list[str] | None = None
    allow_writes: bool = False
    max_turns: int = 10
    timeout: float = 300.0
    fork_turns: int | None = None
    nickname: str | None = None


class Settings(BaseModel):
    model: ModelSettings = Field(default_factory=ModelSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)
    tools: ToolSettings = Field(default_factory=ToolSettings)
    ui: UISettings = Field(default_factory=UISettings)
    subagent: SubAgentSettings = Field(default_factory=SubAgentSettings)
    retry: RetrySettings = Field(default_factory=RetrySettings)
    agents: list[AgentRoleEntry] = Field(default_factory=list)

    def get_max_context_tokens(self) -> int:
        """Get max context tokens for current model
        
        Priority:
        1. agent.max_context_tokens (explicit config file setting)
        2. Model-specific limit from MODEL_CONTEXT_LIMITS
        3. Default 200000
        """
        # 1. Config file takes precedence
        if self.agent.max_context_tokens is not None:
            return self.agent.max_context_tokens
        # 2. Try model matching
        if self.model.current_model:
            return get_model_context_limit(self.model.current_model)
        # 3. Fallback default
        return 200000


DEFAULT_CONFIG = """# CodeFlow Configuration
model:
  base_url: https://api.openai.com/v1
  api_key: ${OPENAI_API_KEY}
  current_model: ""
  current_endpoint: default
  # Legacy single-endpoint fields above are still supported. For multiple
  # providers, configure endpoints and select models as <endpoint-id>/<model>.
  endpoints:
    - id: default
      name: OpenAI
      base_url: https://api.openai.com/v1
      api_key: ${OPENAI_API_KEY}
      protocol: chat
      default_model: ""
      enabled: true
      request_params: {}
      # Models selected from this endpoint (use /auth to discover and pick).
      selected_models: []
  # Extra parameters forwarded to /chat/completions or /responses (optional)
  # request_params:
  #   temperature: 0
  #   max_tokens: 8192

agent:
  # Max context tokens override. When unset, uses model-specific limit
  # from built-in mapping, or 200000 as final fallback.
  # max_context_tokens: 200000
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
  max_threads: 6
  max_depth: 1
  default_timeout: 1800
  default_max_turns: 50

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
    2. Global config: ~/.codeflow/config.yaml or compatible TOML paths
    3. Project config: ./.codeflow/config.yaml or config.toml
    4. Explicit config_path (if provided)
    """
    from codeflow.config.paths import get_global_config_path, get_project_config_path
    
    data = {}
    
    # Load global config first. Keep the historical YAML path, but accept TOML
    # and the legacy misspelled ~/.codflow path used by older local setups.
    for global_path in _config_path_candidates(get_global_config_path(), include_legacy=True):
        if global_path.exists():
            global_data = _load_config_data(global_path)
            data = _deep_merge(data, _expand_env_vars(global_data))
    
    # Then project config (overrides global)
    for project_path in _config_path_candidates(get_project_config_path()):
        if project_path.exists():
            project_data = _load_config_data(project_path)
            data = _deep_merge(data, _expand_env_vars(project_data))
    
    # Finally explicit path (overrides all)
    if config_path and Path(config_path).exists():
        explicit_data = _load_config_data(Path(config_path))
        data = _deep_merge(data, _expand_env_vars(explicit_data))
    
    if data:
        return Settings(**data)
    return Settings()


def _config_path_candidates(primary_path: Path, *, include_legacy: bool = False) -> list[Path]:
    """Return supported config files for one config scope in merge order."""
    candidates = [
        primary_path,
        primary_path.with_suffix(".yml"),
        primary_path.with_suffix(".toml"),
    ]
    if include_legacy:
        legacy_dir = Path.home() / ".codflow"
        candidates.extend([
            legacy_dir / "config.yaml",
            legacy_dir / "config.yml",
            legacy_dir / "config.toml",
        ])

    seen: set[Path] = set()
    unique: list[Path] = []
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        unique.append(path)
    return unique


def _load_config_data(path: Path) -> dict:
    content = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".toml":
        return tomllib.loads(content) or {}
    return yaml.safe_load(content) or {}


def _default_config_save_path() -> Path:
    """Prefer writing back to the existing global config file format.
    Defaults to .toml if no config file exists yet."""
    from codeflow.config.paths import get_global_config_path

    candidates = _config_path_candidates(get_global_config_path(), include_legacy=True)
    for path in reversed(candidates):
        if path.exists():
            return path
    # Default to .toml for new configs
    return get_global_config_path().with_suffix(".toml")


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge two dictionaries, with override taking precedence"""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
            if key == "model":
                _sync_legacy_model_overrides_into_endpoint(result[key], value)
        else:
            result[key] = value
    return result


def _sync_legacy_model_overrides_into_endpoint(model_data: dict, override_model: dict) -> None:
    legacy_keys = {"base_url", "api_key", "current_model", "request_params"}
    if "endpoints" in override_model or not legacy_keys.intersection(override_model):
        return

    endpoints = model_data.get("endpoints")
    if not isinstance(endpoints, list) or not endpoints:
        return

    current_endpoint = model_data.get("current_endpoint") or "default"
    endpoint = next(
        (
            item
            for item in endpoints
            if isinstance(item, dict) and item.get("id") == current_endpoint
        ),
        None,
    )
    if endpoint is None:
        endpoint = next(
            (
                item
                for item in endpoints
                if isinstance(item, dict) and item.get("id") == "default"
            ),
            None,
        )
    if endpoint is None:
        endpoint = endpoints[0] if isinstance(endpoints[0], dict) else None
    if endpoint is None:
        return

    if "base_url" in override_model:
        endpoint["base_url"] = model_data.get("base_url", override_model["base_url"])
    if "api_key" in override_model:
        endpoint["api_key"] = model_data.get("api_key", override_model["api_key"])
    if "request_params" in override_model:
        endpoint["request_params"] = copy.deepcopy(
            model_data.get("request_params", override_model["request_params"]) or {}
        )
    if "current_model" in override_model:
        model_id = str(model_data.get("current_model", override_model["current_model"]) or "")
        endpoint_id = str(endpoint.get("id") or "")
        if endpoint_id and model_id.startswith(f"{endpoint_id}/"):
            model_id = model_id.split("/", 1)[1]
        endpoint["default_model"] = model_id


def _mask_api_keys(data):
    if isinstance(data, dict):
        masked = {}
        env_key = os.environ.get("OPENAI_API_KEY", "")
        for key, value in data.items():
            if (
                key == "api_key"
                and isinstance(value, str)
                and value
                and env_key
                and value == env_key
            ):
                masked[key] = "${OPENAI_API_KEY}"
            else:
                masked[key] = _mask_api_keys(value)
        return masked
    elif isinstance(data, list):
        return [_mask_api_keys(item) for item in data]
    return data


def _toml_key(key: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]+", key):
        return key
    return _toml_string(key)


def _toml_string(value: str) -> str:
    escaped = (
        value
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return _toml_string(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        parts = [
            f"{_toml_key(str(key))} = {_toml_value(item)}"
            for key, item in value.items()
            if item is not None
        ]
        return "{ " + ", ".join(parts) + " }"
    if value is None:
        return '""'
    return _toml_string(str(value))


def _toml_scalar_items(table: dict):
    for key, value in table.items():
        if key == "request_params":
            yield key, value
            continue
        if value is None:
            continue
        if isinstance(value, dict):
            continue
        if isinstance(value, list):
            if not value or any(isinstance(item, dict) for item in value):
                continue
        yield key, value


def _toml_child_tables(table: dict):
    for key, value in table.items():
        if key == "request_params":
            continue
        if isinstance(value, dict):
            yield key, value


def _toml_array_tables(table: dict):
    for key, value in table.items():
        if isinstance(value, list) and all(isinstance(item, dict) for item in value):
            yield key, value


def _write_toml_table(lines: list[str], table: dict, prefix: list[str]) -> None:
    for key, value in _toml_scalar_items(table):
        lines.append(f"{_toml_key(str(key))} = {_toml_value(value)}")

    for key, value in _toml_child_tables(table):
        if lines and lines[-1]:
            lines.append("")
        section = prefix + [str(key)]
        lines.append(f"[{'.'.join(_toml_key(part) for part in section)}]")
        _write_toml_table(lines, value, section)

    for key, values in _toml_array_tables(table):
        section = prefix + [str(key)]
        for item in values:
            if lines and lines[-1]:
                lines.append("")
            lines.append(f"[[{'.'.join(_toml_key(part) for part in section)}]]")
            _write_toml_table(lines, item, section)


def _dump_toml(data: dict) -> str:
    lines: list[str] = []
    _write_toml_table(lines, data, [])
    return "\n".join(lines).rstrip() + "\n"


def save_settings(settings: Settings, config_path: Optional[Path] = None) -> None:
    if config_path is None:
        config_path = _default_config_save_path()

    config_path.parent.mkdir(parents=True, exist_ok=True)

    data = _mask_api_keys(settings.model_dump())
    if config_path.suffix.lower() == ".toml":
        content = _dump_toml(data)
    else:
        content = yaml.dump(data, default_flow_style=False, sort_keys=False)
    config_path.write_text(content, encoding="utf-8")
