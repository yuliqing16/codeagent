use std::fs;

use codeflow_rst::agent::history::SessionManager;
use codeflow_rst::runtime::build_runtime_with_history_dir_and_continue;
use serde_json::Value;
use tempfile::TempDir;

#[test]
fn session_manager_saves_python_compatible_json_shape() {
    let tmp = TempDir::new().unwrap();
    let mut manager = SessionManager::new(tmp.path(), 50).unwrap();
    manager.set_default_cwd("/workspace/demo");
    manager.create_session("gpt-test", "");
    manager.add_message("user", "Please inspect this repository", "chat", None, None, None);
    manager.add_message(
        "assistant",
        "I will inspect it",
        "chat",
        Some(vec![serde_json::json!({
            "id": "call-1",
            "name": "Read",
            "arguments": "{\"file_path\":\"README.md\"}"
        })]),
        None,
        Some("thinking".to_string()),
    );
    manager.add_file("README.md", "# Demo\n", 123.0);
    manager.save_current(None).unwrap();

    let session = manager.current_session().unwrap();
    let path = tmp.path().join(format!("{}.json", session.id));
    let raw: Value = serde_json::from_str(&fs::read_to_string(path).unwrap()).unwrap();

    assert_eq!(raw["model"], "gpt-test");
    assert_eq!(raw["cwd"], "/workspace/demo");
    assert_eq!(raw["title"], "Please inspect this repository");
    assert_eq!(raw["messages"][0]["role"], "user");
    assert_eq!(raw["messages"][1]["tool_calls"][0]["name"], "Read");
    assert_eq!(raw["messages"][1]["reasoning_content"], "thinking");
    assert_eq!(raw["files"][0]["path"], "README.md");
}

#[test]
fn session_manager_loads_existing_python_style_json() {
    let tmp = TempDir::new().unwrap();
    fs::write(
        tmp.path().join("session-1.json"),
        r#"{
  "id": "session-1",
  "created_at": "2026-01-01T00:00:00",
  "updated_at": "2026-01-01T00:01:00",
  "messages": [
    {"role": "user", "content": "hello", "timestamp": "", "kind": "chat"},
    {"role": "tool", "content": "done", "timestamp": "", "kind": "chat", "tool_call_id": "call-1"}
  ],
  "files": [{"path": "a.txt", "content": "alpha", "last_modified": 1.5}],
  "model": "endpoint/model",
  "title": "Loaded",
  "summary": "short",
  "detailed_summary": "long",
  "cwd": "/workspace/demo"
}"#,
    )
    .unwrap();
    let mut manager = SessionManager::new(tmp.path(), 50).unwrap();

    let session = manager.load_session("session-1").unwrap().unwrap();

    assert_eq!(session.id, "session-1");
    assert_eq!(session.messages.len(), 2);
    assert_eq!(session.messages[1].tool_call_id.as_deref(), Some("call-1"));
    assert_eq!(session.files[0].content, "alpha");
    assert_eq!(manager.current_session().unwrap().summary, "short");
}

#[test]
fn session_manager_lists_and_finds_last_session_for_cwd() {
    let tmp = TempDir::new().unwrap();
    fs::write(
        tmp.path().join("old.json"),
        r#"{"id":"old","created_at":"2026-01-01T00:00:00","updated_at":"2026-01-01T00:01:00","messages":[],"files":[],"model":"","title":"Old","cwd":"/a"}"#,
    )
    .unwrap();
    fs::write(
        tmp.path().join("new.json"),
        r#"{"id":"new","created_at":"2026-01-01T00:00:00","updated_at":"2026-01-01T00:02:00","messages":[{"role":"user","content":"x"}],"files":[],"model":"m","title":"New","cwd":"/a"}"#,
    )
    .unwrap();
    fs::write(tmp.path().join("input_prompt.json"), "{}").unwrap();
    let manager = SessionManager::new(tmp.path(), 50).unwrap();

    let sessions = manager.list_sessions().unwrap();

    assert_eq!(sessions.len(), 2);
    assert_eq!(sessions[0].id, "new");
    assert_eq!(sessions[0].message_count, 1);
    assert_eq!(manager.find_last_session_for_cwd("/a").unwrap().as_deref(), Some("new"));
}

#[test]
fn session_chat_messages_restore_tool_calls_and_tool_results() {
    let tmp = TempDir::new().unwrap();
    fs::write(
        tmp.path().join("session-restore.json"),
        r#"{
  "id": "session-restore",
  "created_at": "2026-01-01T00:00:00",
  "updated_at": "2026-01-01T00:01:00",
  "messages": [
    {"role": "user", "content": "read file", "kind": "chat"},
    {
      "role": "assistant",
      "content": "reading",
      "kind": "chat",
      "tool_calls": [{"id":"call-1","type":"function","function":{"name":"Read","arguments":"{\"file_path\":\"a.txt\"}"}}]
    },
    {"role": "tool", "content": "done", "kind": "chat", "tool_call_id": "call-1"},
    {"role": "assistant", "content": "ignored event", "kind": "tool_event"}
  ],
  "files": [],
  "model": "model",
  "title": "Restore",
  "cwd": "/workspace/demo"
}"#,
    )
    .unwrap();
    let mut manager = SessionManager::new(tmp.path(), 50).unwrap();
    let session = manager.load_session("session-restore").unwrap().unwrap();

    let messages = session.chat_messages();

    assert_eq!(messages.len(), 3);
    assert_eq!(messages[0].role, "user");
    assert_eq!(messages[1].tool_calls.as_ref().unwrap()[0]["id"], "call-1");
    assert_eq!(messages[2].role, "tool");
    assert_eq!(messages[2].tool_call_id.as_deref(), Some("call-1"));
}

#[test]
fn runtime_continue_last_restores_latest_session_for_current_cwd() {
    let workspace = TempDir::new().unwrap();
    let history = TempDir::new().unwrap();
    let cwd = workspace.path().display().to_string();
    fs::write(
        history.path().join("older.json"),
        format!(
            r#"{{
  "id": "older",
  "created_at": "2026-01-01T00:00:00",
  "updated_at": "2026-01-01T00:01:00",
  "messages": [{{"role":"user","content":"older","kind":"chat"}}],
  "files": [],
  "model": "old-model",
  "title": "Older",
  "cwd": "{cwd}"
}}"#
        ),
    )
    .unwrap();
    fs::write(
        history.path().join("latest.json"),
        format!(
            r#"{{
  "id": "latest",
  "created_at": "2026-01-01T00:00:00",
  "updated_at": "2026-01-01T00:02:00",
  "messages": [
    {{"role":"user","content":"latest prompt","kind":"chat"}},
    {{"role":"assistant","content":"latest answer","kind":"chat"}}
  ],
  "files": [],
  "model": "new-model",
  "title": "Latest",
  "cwd": "{cwd}"
}}"#
        ),
    )
    .unwrap();
    fs::write(
        history.path().join("other.json"),
        r#"{"id":"other","created_at":"2026-01-01T00:00:00","updated_at":"2026-01-01T00:03:00","messages":[{"role":"user","content":"other","kind":"chat"}],"files":[],"model":"","title":"Other","cwd":"/other"}"#,
    )
    .unwrap();

    let runtime = build_runtime_with_history_dir_and_continue(
        codeflow_rst::config::Settings::default(),
        workspace.path(),
        Some(history.path()),
        true,
    )
    .unwrap();

    assert_eq!(runtime.agent.messages().len(), 2);
    assert_eq!(runtime.agent.messages()[0].content, "latest prompt");
    assert_eq!(runtime.agent.messages()[1].content, "latest answer");
    assert_eq!(
        runtime
            .session_manager
            .lock()
            .unwrap()
            .current_session()
            .unwrap()
            .id,
        "latest"
    );
}
