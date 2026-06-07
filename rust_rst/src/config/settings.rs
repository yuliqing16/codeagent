use std::collections::HashSet;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

use anyhow::{Context, Result};
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ModelProtocol {
    Chat,
    Responses,
}

impl Default for ModelProtocol {
    fn default() -> Self {
        Self::Chat
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ModelEndpointSettings {
    #[serde(default = "default_endpoint_id", deserialize_with = "deserialize_clean_endpoint_id")]
    pub id: String,
    #[serde(default = "default_endpoint_name", deserialize_with = "deserialize_clean_name")]
    pub name: String,
    #[serde(default = "default_base_url", deserialize_with = "deserialize_clean_base_url")]
    pub base_url: String,
    #[serde(default = "default_api_key")]
    pub api_key: String,
    #[serde(default)]
    pub protocol: ModelProtocol,
    #[serde(default)]
    pub default_model: String,
    #[serde(default = "default_true")]
    pub enabled: bool,
    #[serde(default)]
    pub request_params: Map<String, Value>,
    #[serde(default)]
    pub selected_models: Vec<String>,
}

impl Default for ModelEndpointSettings {
    fn default() -> Self {
        Self {
            id: default_endpoint_id(),
            name: default_endpoint_name(),
            base_url: default_base_url(),
            api_key: default_api_key(),
            protocol: ModelProtocol::Chat,
            default_model: String::new(),
            enabled: true,
            request_params: Map::new(),
            selected_models: Vec::new(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ModelSettings {
    #[serde(default = "default_base_url")]
    pub base_url: String,
    #[serde(default = "default_api_key")]
    pub api_key: String,
    #[serde(default)]
    pub current_model: String,
    #[serde(default)]
    pub request_params: Map<String, Value>,
    #[serde(default = "default_endpoint_id")]
    pub current_endpoint: String,
    #[serde(default, deserialize_with = "deserialize_endpoints")]
    pub endpoints: Vec<ModelEndpointSettings>,
}

impl Default for ModelSettings {
    fn default() -> Self {
        let mut settings = Self {
            base_url: default_base_url(),
            api_key: default_api_key(),
            current_model: String::new(),
            request_params: Map::new(),
            current_endpoint: default_endpoint_id(),
            endpoints: Vec::new(),
        };
        settings.ensure_endpoint_list();
        settings.sync_active_endpoint();
        settings
    }
}

impl ModelSettings {
    pub fn normalize(&mut self) {
        self.base_url = clean_base_url(&self.base_url);
        self.current_endpoint = clean_endpoint_id(&self.current_endpoint);
        self.ensure_endpoint_list();
        self.sync_active_endpoint();
    }

    pub fn ensure_endpoint_list(&mut self) {
        if self.endpoints.is_empty() {
            self.endpoints.push(ModelEndpointSettings {
                id: if self.current_endpoint.is_empty() {
                    default_endpoint_id()
                } else {
                    self.current_endpoint.clone()
                },
                name: default_endpoint_name(),
                base_url: clean_base_url(&self.base_url),
                api_key: self.api_key.clone(),
                protocol: ModelProtocol::Chat,
                default_model: self.current_model.clone(),
                enabled: true,
                request_params: self.request_params.clone(),
                selected_models: Vec::new(),
            });
        } else if let Some(index) = self
            .endpoints
            .iter()
            .position(Self::is_placeholder_default_endpoint)
        {
            self.endpoints[index].base_url = clean_base_url(&self.base_url);
            self.endpoints[index].api_key = self.api_key.clone();
            self.endpoints[index].default_model = self.current_model.clone();
            self.endpoints[index].request_params = self.request_params.clone();
        }

        let mut seen = HashSet::new();
        for (index, endpoint) in self.endpoints.iter_mut().enumerate() {
            endpoint.id = clean_endpoint_id(if endpoint.id.is_empty() {
                format!("endpoint-{}", index + 1)
            } else {
                endpoint.id.clone()
            });
            endpoint.name = clean_name(&endpoint.name);
            endpoint.base_url = clean_base_url(&endpoint.base_url);

            if seen.insert(endpoint.id.clone()) {
                continue;
            }

            let base = endpoint.id.clone();
            let mut suffix = 2;
            while seen.contains(&format!("{base}-{suffix}")) {
                suffix += 1;
            }
            endpoint.id = format!("{base}-{suffix}");
            seen.insert(endpoint.id.clone());
        }
    }

    pub fn sync_active_endpoint(&mut self) {
        self.ensure_endpoint_list();
        let (model_endpoint_id, raw_model) = self.sync_model_reference_endpoint();
        let active_index = if let Some(endpoint_id) = model_endpoint_id.as_deref() {
            let has_enabled = self.endpoints.iter().any(|endpoint| endpoint.enabled);
            self.endpoints
                .iter()
                .position(|endpoint| {
                    endpoint.id == endpoint_id && (endpoint.enabled || !has_enabled)
                })
                .or_else(|| self.active_endpoint_index())
        } else {
            self.active_endpoint_index()
        };

        if let Some(index) = active_index {
            let active = &self.endpoints[index];
            self.current_endpoint = active.id.clone();
            self.base_url = active.base_url.clone();
            self.api_key = active.api_key.clone();
            if self.current_model.is_empty() && !active.default_model.is_empty() {
                self.current_model = active.default_model.clone();
            }
        } else {
            self.current_endpoint = default_endpoint_id();
        }

        if active_index.is_none() && model_endpoint_id.is_some() {
            self.current_model.clear();
        } else if let Some(endpoint_id) = model_endpoint_id {
            if !raw_model.is_empty() {
                self.current_model = Self::model_reference(&endpoint_id, &raw_model);
            }
        }
    }

    pub fn split_model_reference(&self, model_id: &str) -> (Option<String>, String) {
        let Some((endpoint_id, raw_model)) = model_id.split_once('/') else {
            return (None, model_id.to_string());
        };
        if self.endpoint_by_id(endpoint_id).is_some() {
            (Some(endpoint_id.to_string()), raw_model.to_string())
        } else {
            (None, model_id.to_string())
        }
    }

    pub fn model_reference(endpoint_id: &str, model_id: &str) -> String {
        let model_id = model_id.trim();
        let endpoint_id = endpoint_id.trim();
        if model_id.is_empty() {
            String::new()
        } else if !endpoint_id.is_empty() && !model_id.starts_with(&format!("{endpoint_id}/")) {
            format!("{endpoint_id}/{model_id}")
        } else {
            model_id.to_string()
        }
    }

    pub fn endpoint_by_id(&self, endpoint_id: &str) -> Option<&ModelEndpointSettings> {
        self.endpoints.iter().find(|endpoint| endpoint.id == endpoint_id)
    }

    pub fn enabled_endpoints(&self) -> Vec<&ModelEndpointSettings> {
        self.endpoints
            .iter()
            .filter(|endpoint| endpoint.enabled)
            .collect()
    }

    pub fn active_endpoint(&self) -> Option<&ModelEndpointSettings> {
        self.active_endpoint_index()
            .and_then(|index| self.endpoints.get(index))
    }

    pub fn set_current_model(&mut self, model_id: impl Into<String>) {
        let model_id = model_id.into();
        let (endpoint_id, raw_model) = self.split_model_reference(&model_id);
        if let Some(endpoint_id) = endpoint_id {
            let has_enabled = self.endpoints.iter().any(|endpoint| endpoint.enabled);
            if let Some(endpoint) = self.endpoint_by_id(&endpoint_id) {
                if endpoint.enabled || !has_enabled {
                    self.current_endpoint = endpoint_id;
                } else {
                    self.sync_active_endpoint();
                    return;
                }
            }
        }

        if !raw_model.is_empty() {
            if let Some(index) = self.active_endpoint_index() {
                self.endpoints[index].default_model = raw_model;
            }
        }
        self.current_model = model_id;
        self.sync_active_endpoint();
    }

    fn sync_model_reference_endpoint(&mut self) -> (Option<String>, String) {
        let (endpoint_id, raw_model) = self.split_model_reference(&self.current_model);
        if let Some(endpoint_id) = endpoint_id.clone() {
            if let Some(endpoint) = self
                .endpoints
                .iter_mut()
                .find(|endpoint| endpoint.id == endpoint_id && endpoint.enabled)
            {
                self.current_endpoint = endpoint_id.clone();
                if !raw_model.is_empty() {
                    endpoint.default_model = raw_model.clone();
                }
            }
        }
        (endpoint_id, raw_model)
    }

    fn active_endpoint_index(&self) -> Option<usize> {
        let active = self
            .endpoints
            .iter()
            .position(|endpoint| endpoint.id == self.current_endpoint);
        let has_enabled = self.endpoints.iter().any(|endpoint| endpoint.enabled);
        if let Some(index) = active {
            if self.endpoints[index].enabled || !has_enabled {
                return Some(index);
            }
        }
        self.endpoints
            .iter()
            .position(|endpoint| endpoint.enabled)
            .or_else(|| (!self.endpoints.is_empty()).then_some(0))
    }

    fn is_placeholder_default_endpoint(endpoint: &ModelEndpointSettings) -> bool {
        endpoint.id == "default"
            && (endpoint.base_url.is_empty() || endpoint.base_url == default_base_url())
            && endpoint.api_key.is_empty()
            && endpoint.default_model.is_empty()
            && endpoint.request_params.is_empty()
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AgentSettings {
    #[serde(default)]
    pub max_context_tokens: Option<u64>,
    #[serde(default = "default_true")]
    pub auto_compress: bool,
    #[serde(default)]
    pub require_tool_confirm: bool,
    #[serde(default = "default_compress_threshold")]
    pub compress_threshold: f64,
    #[serde(default = "default_warn_threshold")]
    pub warn_threshold: f64,
    #[serde(default = "default_prune_protect_tokens")]
    pub prune_protect_tokens: u64,
    #[serde(default = "default_prune_minimum_tokens")]
    pub prune_minimum_tokens: u64,
    #[serde(default = "default_compress_max_retries")]
    pub compress_max_retries: u64,
    #[serde(default = "default_true")]
    pub compress_add_continue: bool,
}

impl Default for AgentSettings {
    fn default() -> Self {
        Self {
            max_context_tokens: None,
            auto_compress: true,
            require_tool_confirm: false,
            compress_threshold: default_compress_threshold(),
            warn_threshold: default_warn_threshold(),
            prune_protect_tokens: default_prune_protect_tokens(),
            prune_minimum_tokens: default_prune_minimum_tokens(),
            compress_max_retries: default_compress_max_retries(),
            compress_add_continue: true,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RetrySettings {
    #[serde(default = "default_retry_max_attempts")]
    pub max_attempts: u64,
    #[serde(default = "default_retry_initial_wait")]
    pub initial_wait: f64,
    #[serde(default = "default_retry_max_wait")]
    pub max_wait: f64,
    #[serde(default = "default_retry_jitter")]
    pub jitter: f64,
    #[serde(default = "default_true")]
    pub retry_on_timeout: bool,
    #[serde(default = "default_true")]
    pub retry_on_429: bool,
    #[serde(default = "default_true")]
    pub retry_on_5xx: bool,
    #[serde(default = "default_true")]
    pub retry_on_network: bool,
}

impl Default for RetrySettings {
    fn default() -> Self {
        Self {
            max_attempts: default_retry_max_attempts(),
            initial_wait: default_retry_initial_wait(),
            max_wait: default_retry_max_wait(),
            jitter: default_retry_jitter(),
            retry_on_timeout: true,
            retry_on_429: true,
            retry_on_5xx: true,
            retry_on_network: true,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ShellToolSettings {
    #[serde(default = "default_shell_timeout")]
    pub timeout: u64,
    #[serde(default = "default_blocked_commands")]
    pub blocked_commands: Vec<String>,
}

impl Default for ShellToolSettings {
    fn default() -> Self {
        Self {
            timeout: default_shell_timeout(),
            blocked_commands: default_blocked_commands(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ToolSettings {
    #[serde(default)]
    pub shell: ShellToolSettings,
    #[serde(default = "default_tool_timeout_ms")]
    pub default_timeout_ms: u64,
    #[serde(default = "default_security_level")]
    pub security_level: String,
    #[serde(default)]
    pub allow_workspace_escape: bool,
}

impl Default for ToolSettings {
    fn default() -> Self {
        Self {
            shell: ShellToolSettings::default(),
            default_timeout_ms: default_tool_timeout_ms(),
            security_level: default_security_level(),
            allow_workspace_escape: false,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct UiSettings {
    #[serde(default = "default_theme")]
    pub theme: String,
    #[serde(default = "default_true")]
    pub show_preview: bool,
}

impl Default for UiSettings {
    fn default() -> Self {
        Self {
            theme: default_theme(),
            show_preview: true,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SubAgentSettings {
    #[serde(default = "default_subagent_max_threads")]
    pub max_threads: u64,
    #[serde(default = "default_subagent_max_depth")]
    pub max_depth: u64,
    #[serde(default = "default_subagent_timeout")]
    pub default_timeout: u64,
    #[serde(default = "default_subagent_max_turns")]
    pub default_max_turns: u64,
}

impl Default for SubAgentSettings {
    fn default() -> Self {
        Self {
            max_threads: default_subagent_max_threads(),
            max_depth: default_subagent_max_depth(),
            default_timeout: default_subagent_timeout(),
            default_max_turns: default_subagent_max_turns(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AgentRoleEntry {
    pub name: String,
    #[serde(default)]
    pub description: String,
    #[serde(default)]
    pub instructions: String,
    #[serde(default)]
    pub model: Option<String>,
    #[serde(default)]
    pub tools: Option<Vec<String>>,
    #[serde(default)]
    pub allow_writes: bool,
    #[serde(default = "default_role_max_turns")]
    pub max_turns: u64,
    #[serde(default = "default_role_timeout")]
    pub timeout: f64,
    #[serde(default)]
    pub fork_turns: Option<u64>,
    #[serde(default)]
    pub nickname: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Settings {
    #[serde(default)]
    pub model: ModelSettings,
    #[serde(default)]
    pub agent: AgentSettings,
    #[serde(default)]
    pub tools: ToolSettings,
    #[serde(default)]
    pub ui: UiSettings,
    #[serde(default)]
    pub subagent: SubAgentSettings,
    #[serde(default)]
    pub retry: RetrySettings,
    #[serde(default)]
    pub agents: Vec<AgentRoleEntry>,
}

impl Default for Settings {
    fn default() -> Self {
        let mut settings = Self {
            model: ModelSettings::default(),
            agent: AgentSettings::default(),
            tools: ToolSettings::default(),
            ui: UiSettings::default(),
            subagent: SubAgentSettings::default(),
            retry: RetrySettings::default(),
            agents: Vec::new(),
        };
        settings.normalize();
        settings
    }
}

impl Settings {
    pub fn normalize(&mut self) {
        self.model.normalize();
    }

    pub fn get_max_context_tokens(&self) -> u64 {
        self.agent
            .max_context_tokens
            .unwrap_or_else(|| get_model_context_limit(&self.model.current_model, 200_000))
    }
}

pub fn load_settings(config_path: Option<&Path>) -> Result<Settings> {
    let home = dirs::home_dir().context("Unable to resolve home directory")?;
    load_settings_from_roots(&home, &env::current_dir()?, config_path)
}

pub fn load_settings_from_roots(
    home: &Path,
    cwd: &Path,
    config_path: Option<&Path>,
) -> Result<Settings> {
    let mut data = Value::Object(Map::new());

    for path in config_path_candidates(&home.join(".codeflow").join("config.yaml"), true, home) {
        if path.exists() {
            let loaded = load_config_data(&path)?;
            data = deep_merge(data, expand_env_vars(loaded));
        }
    }

    for path in config_path_candidates(&cwd.join(".codeflow").join("config.yaml"), false, home) {
        if path.exists() {
            let loaded = load_config_data(&path)?;
            data = deep_merge(data, expand_env_vars(loaded));
        }
    }

    if let Some(path) = config_path {
        if path.exists() {
            let loaded = load_config_data(path)?;
            data = deep_merge(data, expand_env_vars(loaded));
        }
    }

    let mut settings: Settings = if data.as_object().is_some_and(|object| object.is_empty()) {
        Settings::default()
    } else {
        serde_json::from_value(data).context("Invalid CodeFlow config")?
    };
    settings.normalize();
    Ok(settings)
}

pub fn default_global_config_path() -> Result<PathBuf> {
    Ok(dirs::home_dir()
        .context("Unable to resolve home directory")?
        .join(".codeflow")
        .join("config.yaml"))
}

pub fn default_project_config_path() -> Result<PathBuf> {
    Ok(env::current_dir()?.join(".codeflow").join("config.yaml"))
}

pub fn config_path_candidates(primary_path: &Path, include_legacy: bool, home: &Path) -> Vec<PathBuf> {
    let mut candidates = vec![
        primary_path.to_path_buf(),
        primary_path.with_extension("yml"),
        primary_path.with_extension("toml"),
    ];

    if include_legacy {
        let legacy_dir = home.join(".codflow");
        candidates.push(legacy_dir.join("config.yaml"));
        candidates.push(legacy_dir.join("config.yml"));
        candidates.push(legacy_dir.join("config.toml"));
    }

    let mut seen = HashSet::new();
    candidates
        .into_iter()
        .filter(|path| seen.insert(path.clone()))
        .collect()
}

pub fn get_model_context_limit(model_id: &str, default: u64) -> u64 {
    let actual_model = model_id.rsplit('/').next().unwrap_or(model_id);
    let limits = model_context_limits();

    if let Some(limit) = limits
        .iter()
        .find_map(|(model, limit)| (*model == model_id).then_some(*limit))
    {
        return limit;
    }
    if let Some(limit) = limits
        .iter()
        .find_map(|(model, limit)| (*model == actual_model).then_some(*limit))
    {
        return limit;
    }

    let mut sorted = limits;
    sorted.sort_by_key(|(model, _)| std::cmp::Reverse(model.len()));
    sorted
        .into_iter()
        .find_map(|(model, limit)| actual_model.starts_with(model).then_some(limit))
        .unwrap_or(default)
}

fn load_config_data(path: &Path) -> Result<Value> {
    let content = fs::read_to_string(path)
        .with_context(|| format!("Unable to read config {}", path.display()))?;
    let value = if path.extension().is_some_and(|extension| extension == "toml") {
        let toml_value: toml::Value = toml::from_str(&content)
            .with_context(|| format!("Invalid TOML config {}", path.display()))?;
        serde_json::to_value(toml_value)?
    } else {
        serde_yaml::from_str(&content)
            .with_context(|| format!("Invalid YAML config {}", path.display()))?
    };
    Ok(value)
}

fn expand_env_vars(value: Value) -> Value {
    match value {
        Value::String(text) => Value::String(expand_env_string(&text)),
        Value::Array(items) => Value::Array(items.into_iter().map(expand_env_vars).collect()),
        Value::Object(object) => Value::Object(
            object
                .into_iter()
                .map(|(key, value)| (key, expand_env_vars(value)))
                .collect(),
        ),
        other => other,
    }
}

fn expand_env_string(value: &str) -> String {
    let pattern = Regex::new(r"\$\{([^}]+)\}").expect("valid env regex");
    pattern
        .replace_all(value, |captures: &regex::Captures<'_>| {
            env::var(&captures[1]).unwrap_or_default()
        })
        .into_owned()
}

fn deep_merge(base: Value, override_value: Value) -> Value {
    match (base, override_value) {
        (Value::Object(mut base), Value::Object(override_object)) => {
            for (key, value) in override_object {
                if let Some(existing) = base.remove(&key) {
                    let merged = deep_merge(existing, value.clone());
                    base.insert(key.clone(), merged);
                    if key == "model" {
                        if let Some(model_data) = base.get_mut(&key) {
                            sync_legacy_model_overrides_into_endpoint(model_data, &value);
                        }
                    }
                } else {
                    base.insert(key, value);
                }
            }
            Value::Object(base)
        }
        (_, override_value) => override_value,
    }
}

fn sync_legacy_model_overrides_into_endpoint(model_data: &mut Value, override_model: &Value) {
    let Some(override_object) = override_model.as_object() else {
        return;
    };
    if override_object.contains_key("endpoints")
        || !["base_url", "api_key", "current_model", "request_params"]
            .iter()
            .any(|key| override_object.contains_key(*key))
    {
        return;
    }

    let Some(model_object) = model_data.as_object_mut() else {
        return;
    };
    let current_endpoint = model_object
        .get("current_endpoint")
        .and_then(Value::as_str)
        .unwrap_or("default")
        .to_string();
    let base_url = model_object.get("base_url").cloned();
    let api_key = model_object.get("api_key").cloned();
    let request_params = model_object
        .get("request_params")
        .cloned()
        .unwrap_or_else(|| Value::Object(Map::new()));
    let current_model = model_object
        .get("current_model")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_string();

    let Some(endpoints) = model_object
        .get_mut("endpoints")
        .and_then(Value::as_array_mut)
    else {
        return;
    };
    if endpoints.is_empty() {
        return;
    }

    let endpoint_index = endpoints
        .iter()
        .position(|item| item.get("id").and_then(Value::as_str) == Some(&current_endpoint))
        .or_else(|| {
            endpoints
                .iter()
                .position(|item| item.get("id").and_then(Value::as_str) == Some("default"))
        })
        .unwrap_or(0);

    let Some(endpoint) = endpoints[endpoint_index].as_object_mut() else {
        return;
    };

    if override_object.contains_key("base_url") {
        if let Some(value) = base_url {
            endpoint.insert("base_url".to_string(), value);
        }
    }
    if override_object.contains_key("api_key") {
        if let Some(value) = api_key {
            endpoint.insert("api_key".to_string(), value);
        }
    }
    if override_object.contains_key("request_params") {
        endpoint.insert("request_params".to_string(), request_params);
    }
    if override_object.contains_key("current_model") {
        let mut model_id = current_model;
        let endpoint_id = endpoint
            .get("id")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .to_string();
        if !endpoint_id.is_empty() && model_id.starts_with(&format!("{endpoint_id}/")) {
            model_id = model_id
                .split_once('/')
                .map(|(_, raw)| raw.to_string())
                .unwrap_or(model_id);
        }
        endpoint.insert("default_model".to_string(), Value::String(model_id));
    }
}

fn deserialize_clean_endpoint_id<'de, D>(deserializer: D) -> std::result::Result<String, D::Error>
where
    D: serde::Deserializer<'de>,
{
    let value = Option::<String>::deserialize(deserializer)?;
    Ok(clean_endpoint_id(value.unwrap_or_else(default_endpoint_id)))
}

fn deserialize_clean_base_url<'de, D>(deserializer: D) -> std::result::Result<String, D::Error>
where
    D: serde::Deserializer<'de>,
{
    let value = Option::<String>::deserialize(deserializer)?;
    Ok(clean_base_url(&value.unwrap_or_default()))
}

fn deserialize_clean_name<'de, D>(deserializer: D) -> std::result::Result<String, D::Error>
where
    D: serde::Deserializer<'de>,
{
    let value = Option::<String>::deserialize(deserializer)?;
    Ok(clean_name(&value.unwrap_or_else(default_endpoint_name)))
}

fn deserialize_endpoints<'de, D>(
    deserializer: D,
) -> std::result::Result<Vec<ModelEndpointSettings>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    let value = Value::deserialize(deserializer)?;
    if let Value::Object(object) = value {
        let mut endpoints = Vec::new();
        for (endpoint_id, endpoint_value) in object {
            if let Value::Object(mut endpoint_object) = endpoint_value {
                endpoint_object
                    .entry("id".to_string())
                    .or_insert_with(|| Value::String(endpoint_id));
                endpoints.push(
                    serde_json::from_value(Value::Object(endpoint_object))
                        .map_err(serde::de::Error::custom)?,
                );
            }
        }
        Ok(endpoints)
    } else {
        serde_json::from_value(value).map_err(serde::de::Error::custom)
    }
}

fn clean_endpoint_id(value: impl AsRef<str>) -> String {
    let trimmed = value.as_ref().trim().to_ascii_lowercase();
    let re = Regex::new(r"[^a-z0-9_.-]+").expect("valid endpoint id regex");
    let cleaned = re.replace_all(&trimmed, "-");
    let cleaned = cleaned.trim_matches('-');
    if cleaned.is_empty() {
        default_endpoint_id()
    } else {
        cleaned.to_string()
    }
}

fn clean_base_url(value: &str) -> String {
    value.trim().trim_end_matches('/').to_string()
}

fn clean_name(value: &str) -> String {
    let value = value.trim();
    if value.is_empty() {
        default_endpoint_name()
    } else {
        value.to_string()
    }
}

fn default_true() -> bool {
    true
}

fn default_endpoint_id() -> String {
    "default".to_string()
}

fn default_endpoint_name() -> String {
    "Default".to_string()
}

fn default_base_url() -> String {
    "https://api.openai.com/v1".to_string()
}

fn default_api_key() -> String {
    env::var("OPENAI_API_KEY").unwrap_or_default()
}

fn default_compress_threshold() -> f64 {
    0.92
}

fn default_warn_threshold() -> f64 {
    0.80
}

fn default_prune_protect_tokens() -> u64 {
    40_000
}

fn default_prune_minimum_tokens() -> u64 {
    20_000
}

fn default_compress_max_retries() -> u64 {
    3
}

fn default_retry_max_attempts() -> u64 {
    5
}

fn default_retry_initial_wait() -> f64 {
    1.0
}

fn default_retry_max_wait() -> f64 {
    60.0
}

fn default_retry_jitter() -> f64 {
    5.0
}

fn default_shell_timeout() -> u64 {
    30
}

fn default_blocked_commands() -> Vec<String> {
    vec!["rm -rf /".to_string(), "mkfs".to_string()]
}

fn default_tool_timeout_ms() -> u64 {
    300_000
}

fn default_security_level() -> String {
    "simple".to_string()
}

fn default_theme() -> String {
    "dark".to_string()
}

fn default_subagent_max_threads() -> u64 {
    6
}

fn default_subagent_max_depth() -> u64 {
    1
}

fn default_subagent_timeout() -> u64 {
    1800
}

fn default_subagent_max_turns() -> u64 {
    50
}

fn default_role_max_turns() -> u64 {
    10
}

fn default_role_timeout() -> f64 {
    300.0
}

fn model_context_limits() -> Vec<(&'static str, u64)> {
    vec![
        ("gpt-4o", 128_000),
        ("gpt-4o-mini", 128_000),
        ("gpt-4-turbo", 128_000),
        ("gpt-4", 8_192),
        ("gpt-3.5-turbo", 16_385),
        ("o1-preview", 128_000),
        ("o1-mini", 128_000),
        ("o3-mini", 200_000),
        ("claude-3-5-sonnet-latest", 200_000),
        ("claude-3-5-sonnet-20241022", 200_000),
        ("claude-3-opus-latest", 200_000),
        ("deepseek-chat", 64_000),
        ("deepseek-reasoner", 64_000),
        ("deepseek-coder", 64_000),
        ("gemini-1.5-pro", 2_000_000),
        ("gemini-1.5-flash", 1_000_000),
        ("gemini-2.0-flash-exp", 1_000_000),
        ("qwen-max", 32_000),
        ("qwen-plus", 32_000),
        ("qwen-turbo", 32_000),
        ("moonshot-v1-128k", 128_000),
        ("moonshot-v1-32k", 32_000),
        ("moonshot-v1-8k", 8_000),
        ("mistral-large-latest", 128_000),
        ("command-r-plus", 128_000),
        ("sonar-pro", 200_000),
        ("glm-4.7", 200_000),
        ("glm-5", 200_000),
        ("minimax-m2.5", 1_000_000),
        ("step-3.5-flash", 256_000),
    ]
}
