use std::fs;

use codeflow_rst::project_context::load_project_context;
use codeflow_rst::runtime::build_runtime;
use tempfile::TempDir;

#[test]
fn loads_project_docs_from_repo_root_to_cwd() {
    let tmp = TempDir::new().unwrap();
    let repo = tmp.path().join("repo");
    let nested = repo.join("packages/app");
    fs::create_dir_all(&nested).unwrap();
    fs::create_dir(repo.join(".git")).unwrap();
    fs::write(repo.join("AGENTS.md"), "root rules").unwrap();
    fs::write(repo.join("CLAUDE.md"), "root claude rules").unwrap();
    fs::write(repo.join("packages/AGENTS.md"), "package rules").unwrap();
    fs::write(nested.join("AGENTS.md"), "app rules").unwrap();
    fs::write(nested.join("CLAUDE.md"), "app claude rules").unwrap();

    let context = load_project_context(&nested).unwrap();

    let names = context
        .project_docs
        .iter()
        .map(|doc| doc.name.as_str())
        .collect::<Vec<_>>();
    assert_eq!(
        names,
        vec![
            "AGENTS.md",
            "CLAUDE.md",
            "packages/AGENTS.md",
            "packages/app/AGENTS.md",
            "packages/app/CLAUDE.md",
        ]
    );
    assert_eq!(context.project_docs[0].content, "root rules");
    assert_eq!(context.project_docs[4].content, "app claude rules");
}

#[test]
fn loads_system_prompt_override_and_append() {
    let tmp = TempDir::new().unwrap();
    let config_dir = tmp.path().join(".codeflow");
    fs::create_dir(&config_dir).unwrap();
    fs::write(config_dir.join("SYSTEM.md"), "Custom system prompt").unwrap();
    fs::write(config_dir.join("APPEND_SYSTEM.md"), "Extra system rules").unwrap();

    let context = load_project_context(tmp.path()).unwrap();

    assert_eq!(
        context.system_prompt.as_deref(),
        Some("Custom system prompt\n\nExtra system rules")
    );
}

#[test]
fn runtime_loads_project_context_without_polluting_conversation_history() {
    let tmp = TempDir::new().unwrap();
    fs::create_dir(tmp.path().join(".git")).unwrap();
    fs::write(tmp.path().join("AGENTS.md"), "project instructions").unwrap();
    let config_dir = tmp.path().join(".codeflow");
    fs::create_dir(&config_dir).unwrap();
    fs::write(config_dir.join("APPEND_SYSTEM.md"), "extra system rules").unwrap();

    let runtime = build_runtime(codeflow_rst::config::Settings::default(), tmp.path()).unwrap();

    assert!(runtime.agent.messages().is_empty());
    assert_eq!(runtime.agent.project_context().project_docs[0].name, "AGENTS.md");
    assert_eq!(
        runtime.agent.project_context().project_docs[0].content,
        "project instructions"
    );
    let model_messages = runtime.agent.model_messages();
    assert_eq!(model_messages[0].role, "system");
    assert!(model_messages[0].content.as_str().unwrap().contains("extra system rules"));
    assert!(model_messages[0].content.as_str().unwrap().contains("AGENTS.md"));
    assert!(model_messages[0].content.as_str().unwrap().contains("project instructions"));
}
