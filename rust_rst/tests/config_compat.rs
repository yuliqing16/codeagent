use std::fs;

use codeflow_rst::config::{get_model_context_limit, load_settings_from_roots};
use tempfile::TempDir;

#[test]
fn loads_defaults_when_no_config_exists() {
    let home = TempDir::new().unwrap();
    let cwd = TempDir::new().unwrap();

    let settings = load_settings_from_roots(home.path(), cwd.path(), None).unwrap();

    assert_eq!(settings.model.base_url, "https://api.openai.com/v1");
    assert_eq!(settings.model.current_endpoint, "default");
    assert_eq!(settings.model.endpoints.len(), 1);
    assert_eq!(settings.model.endpoints[0].id, "default");
    assert_eq!(settings.tools.security_level, "simple");
    assert_eq!(settings.subagent.default_timeout, 1800);
}

#[test]
fn project_yaml_overrides_global_yaml_and_syncs_legacy_fields() {
    let home = TempDir::new().unwrap();
    let cwd = TempDir::new().unwrap();
    let global_dir = home.path().join(".codeflow");
    let project_dir = cwd.path().join(".codeflow");
    fs::create_dir_all(&global_dir).unwrap();
    fs::create_dir_all(&project_dir).unwrap();

    fs::write(
        global_dir.join("config.yaml"),
        r#"
model:
  base_url: https://global.example/v1
  api_key: global-key
  current_model: global-model
agent:
  max_context_tokens: 12345
"#,
    )
    .unwrap();
    fs::write(
        project_dir.join("config.yaml"),
        r#"
model:
  base_url: https://project.example/v1/
  api_key: project-key
  current_model: project-model
tools:
  allow_workspace_escape: true
"#,
    )
    .unwrap();

    let settings = load_settings_from_roots(home.path(), cwd.path(), None).unwrap();

    assert_eq!(settings.model.base_url, "https://project.example/v1");
    assert_eq!(settings.model.api_key, "project-key");
    assert_eq!(settings.model.current_model, "project-model");
    assert_eq!(settings.model.endpoints[0].base_url, "https://project.example/v1");
    assert_eq!(settings.model.endpoints[0].api_key, "project-key");
    assert_eq!(settings.model.endpoints[0].default_model, "project-model");
    assert_eq!(settings.agent.max_context_tokens, Some(12345));
    assert!(settings.tools.allow_workspace_escape);
}

#[test]
fn toml_keyed_endpoint_tables_are_accepted() {
    let home = TempDir::new().unwrap();
    let cwd = TempDir::new().unwrap();
    let project_dir = cwd.path().join(".codeflow");
    fs::create_dir_all(&project_dir).unwrap();
    fs::write(
        project_dir.join("config.toml"),
        r#"
[model]
current_endpoint = "local"
current_model = "local/llama"

[model.endpoints.local]
name = "Local"
base_url = "http://localhost:11434/v1"
api_key = "ollama"
default_model = "llama"
enabled = true

[model.endpoints.disabled]
name = "Disabled"
base_url = "https://disabled.example/v1"
api_key = "disabled"
default_model = "unused"
enabled = false
"#,
    )
    .unwrap();

    let settings = load_settings_from_roots(home.path(), cwd.path(), None).unwrap();

    assert_eq!(settings.model.endpoints.len(), 2);
    assert_eq!(settings.model.current_endpoint, "local");
    assert_eq!(settings.model.base_url, "http://localhost:11434/v1");
    assert_eq!(settings.model.current_model, "local/llama");
    let local = settings
        .model
        .endpoints
        .iter()
        .find(|endpoint| endpoint.id == "local")
        .unwrap();
    assert_eq!(local.default_model, "llama");
}

#[test]
fn disabled_current_endpoint_falls_back_to_first_enabled_endpoint() {
    let home = TempDir::new().unwrap();
    let cwd = TempDir::new().unwrap();
    let project_dir = cwd.path().join(".codeflow");
    fs::create_dir_all(&project_dir).unwrap();
    fs::write(
        project_dir.join("config.yaml"),
        r#"
model:
  current_endpoint: disabled
  endpoints:
    - id: disabled
      name: Disabled
      base_url: https://disabled.example/v1
      api_key: disabled
      default_model: nope
      enabled: false
    - id: enabled
      name: Enabled
      base_url: https://enabled.example/v1
      api_key: enabled-key
      default_model: yes
      enabled: true
"#,
    )
    .unwrap();

    let settings = load_settings_from_roots(home.path(), cwd.path(), None).unwrap();

    assert_eq!(settings.model.current_endpoint, "enabled");
    assert_eq!(settings.model.base_url, "https://enabled.example/v1");
    assert_eq!(settings.model.current_model, "yes");
}

#[test]
fn context_limits_match_known_endpoint_model_references() {
    assert_eq!(get_model_context_limit("openai/gpt-4o", 200000), 128000);
    assert_eq!(
        get_model_context_limit("custom/gpt-4o-2024-08-06", 200000),
        128000
    );
    assert_eq!(get_model_context_limit("unknown-model", 200000), 200000);
}
