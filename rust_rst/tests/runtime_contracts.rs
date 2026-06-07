use std::fs;
use std::sync::{Arc, Mutex};

use async_trait::async_trait;
use codeflow_rst::config::{ModelEndpointSettings, ModelProtocol, RetrySettings};
use codeflow_rst::agent::{Agent, ModelResponder, chat_tool_call_value};
use codeflow_rst::model::{ChatMessage, ModelResponse, OpenAiClient, StreamChunk};
use codeflow_rst::runtime::{
    build_runtime, build_runtime_with_history_dir, run_headless_result, run_headless_with_runtime,
};
use codeflow_rst::tools::{
    BashTool, EditTool, FileState, FormatTool, GlobTool, GrepTool, LsTool, MultiEditTool,
    PatchApplyTool, ReadBatchTool, ReadTool, RepoMapTool, RevertOwnChangesTool, Tool, TodoWriteTool,
    ToolRegistry, VerifyTool, WriteTool,
};
use serde_json::{Map, Value, json};
use tempfile::TempDir;

#[test]
fn chat_payload_adds_usage_stream_options_and_filters_reserved_params() {
    let mut request_params = Map::new();
    request_params.insert("temperature".to_string(), json!(0));
    request_params.insert("model".to_string(), json!("ignored"));
    let endpoint = ModelEndpointSettings {
        id: "local".to_string(),
        base_url: "http://localhost:11434/v1".to_string(),
        api_key: "key".to_string(),
        ..ModelEndpointSettings::default()
    };
    let client = OpenAiClient::new(
        endpoint.base_url.clone(),
        endpoint.api_key.clone(),
        RetrySettings::default(),
        request_params,
        vec![endpoint.clone()],
        "local",
    )
    .unwrap();

    let payload = client.chat_payload(
        &endpoint,
        "llama",
        &[ChatMessage::text("user", "hello")],
        Some(&[json!({"type": "function", "function": {"name": "Grep"}})]),
        true,
    );

    assert_eq!(payload["model"], "llama");
    assert_eq!(payload["temperature"], 0);
    assert_eq!(payload["stream_options"]["include_usage"], true);
    assert_eq!(payload["tools"][0]["function"]["name"], "Grep");
}

#[test]
fn responses_payload_converts_openai_function_tool_schema() {
    let endpoint = ModelEndpointSettings {
        id: "openai".to_string(),
        protocol: ModelProtocol::Responses,
        ..ModelEndpointSettings::default()
    };
    let client = OpenAiClient::new(
        endpoint.base_url.clone(),
        endpoint.api_key.clone(),
        RetrySettings::default(),
        Map::new(),
        vec![endpoint.clone()],
        "openai",
    )
    .unwrap();

    let payload = client.responses_payload(
        &endpoint,
        "gpt-4o",
        &[ChatMessage::text("user", "hello")],
        Some(&[json!({
            "type": "function",
            "function": {
                "name": "Read",
                "description": "Read files",
                "parameters": {"type": "object"}
            }
        })]),
        true,
    );

    assert_eq!(payload["model"], "gpt-4o");
    assert_eq!(payload["input"][0]["role"], "user");
    assert_eq!(payload["tools"][0]["type"], "function");
    assert_eq!(payload["tools"][0]["name"], "Read");
    assert!(payload["tools"][0].get("function").is_none());
}

#[test]
fn tool_registry_outputs_specs_in_deterministic_name_order() {
    let tmp = TempDir::new().unwrap();
    let mut registry = ToolRegistry::new();
    registry.register(GrepTool::new(tmp.path()));
    registry.register(BashTool::new(30_000, vec![]));
    registry.register(GlobTool::new(tmp.path()));

    assert_eq!(registry.list_names(), vec!["Bash", "Glob", "Grep"]);
    let names: Vec<_> = registry
        .specs()
        .into_iter()
        .map(|spec| spec["function"]["name"].as_str().unwrap().to_string())
        .collect();
    assert_eq!(names, vec!["Bash", "Glob", "Grep"]);
}

#[test]
fn runtime_builder_registers_core_commands_and_tools() {
    let tmp = TempDir::new().unwrap();
    let runtime = build_runtime(codeflow_rst::config::Settings::default(), tmp.path()).unwrap();

    let tool_names = runtime.tools.list_names();
    assert!(tool_names.contains(&"TodoWrite".to_string()));
    assert!(tool_names.contains(&"Verify".to_string()));
    assert!(tool_names.contains(&"Diff".to_string()));
    assert!(runtime.command_service.registry.get("tools").is_some());
    assert!(runtime.command_service.registry.get("status").is_some());
}

#[tokio::test]
async fn repo_map_lists_python_symbols() {
    let tmp = TempDir::new().unwrap();
    let pkg = tmp.path().join("pkg");
    fs::create_dir(&pkg).unwrap();
    fs::write(
        pkg.join("service.py"),
        concat!(
            "import os\n",
            "from pathlib import Path\n",
            "\n",
            "class Service:\n",
            "    async def run(self):\n",
            "        pass\n",
            "\n",
            "def helper():\n",
            "    return 1\n",
        ),
    )
    .unwrap();
    let tool = RepoMapTool::new(tmp.path());

    let result = tool
        .execute(json!({"path": tmp.path().display().to_string()}))
        .await
        .unwrap();

    assert!(result.contains("pkg/service.py:1 import os"));
    assert!(result.contains("pkg/service.py:2 import_from pathlib Path"));
    assert!(result.contains("pkg/service.py:4 class Service"));
    assert!(result.contains("pkg/service.py:5 method Service.run"));
    assert!(result.contains("pkg/service.py:8 function helper"));
}

#[tokio::test]
async fn repo_map_filters_by_query_and_limit() {
    let tmp = TempDir::new().unwrap();
    fs::write(
        tmp.path().join("app.py"),
        "def alpha():\n    pass\n\ndef beta():\n    pass\n",
    )
    .unwrap();
    let tool = RepoMapTool::new(tmp.path());

    let result = tool
        .execute(json!({
            "path": tmp.path().display().to_string(),
            "query": "beta",
            "limit": 1
        }))
        .await
        .unwrap();

    assert!(result.contains("beta"));
    assert!(!result.contains("alpha"));
    assert_eq!(result.lines().count(), 1);
}

#[tokio::test]
async fn todo_write_matches_codex_style_plan_output() {
    let tool = TodoWriteTool::new();

    let result = tool
        .execute(json!({
            "todos": [
                {"id": "1", "content": "First task", "status": "pending"},
                {"id": "2", "content": "Second task", "status": "in_progress"},
                {"id": "3", "content": "Third task", "status": "completed"}
            ]
        }))
        .await
        .unwrap();

    assert_eq!(
        result,
        "Updated Plan\n  └ □ First task\n    □ Second task\n    ✔ Third task"
    );
    assert_eq!(tool.get_todos().len(), 3);
}

#[tokio::test]
async fn read_tool_outputs_header_and_one_based_line_numbers() {
    let tmp = TempDir::new().unwrap();
    fs::write(tmp.path().join("lines.txt"), "a\nb\nc\n").unwrap();
    let tool = ReadTool::new(tmp.path(), FileState::default());

    let result = tool
        .execute(json!({"file_path": "lines.txt", "offset": 2, "limit": 2}))
        .await
        .unwrap();

    assert!(result.lines().next().unwrap().starts_with("# File: lines.txt"));
    assert!(result.contains("2: b"));
    assert!(result.contains("3: c"));
    assert!(!result.contains("1: a"));
}

#[tokio::test]
async fn read_batch_reads_multiple_files_and_reports_missing_sections() {
    let tmp = TempDir::new().unwrap();
    fs::write(tmp.path().join("a.txt"), "hello from a").unwrap();
    fs::write(tmp.path().join("b.txt"), "hello from b").unwrap();
    let tool = ReadBatchTool::new(tmp.path(), FileState::default());

    let result = tool
        .execute(json!({"file_paths": ["a.txt", "missing.txt", "b.txt"]}))
        .await
        .unwrap();

    assert!(result.contains("hello from a"));
    assert!(result.contains("Error: File not found: missing.txt"));
    assert!(result.contains("hello from b"));
    assert!(result.contains("\n---\n"));
}

#[tokio::test]
async fn read_batch_rejects_empty_file_paths() {
    let tmp = TempDir::new().unwrap();
    let tool = ReadBatchTool::new(tmp.path(), FileState::default());

    let result = tool.execute(json!({"file_paths": []})).await.unwrap();

    assert!(result.contains("Error"));
}

#[tokio::test]
async fn write_tool_simple_mode_overwrites_without_prior_read() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("existing.txt");
    fs::write(&path, "old").unwrap();
    let tool = WriteTool::new(tmp.path(), FileState::default(), "simple");

    let result = tool
        .execute(json!({"file_path": "existing.txt", "content": "new"}))
        .await
        .unwrap();

    assert!(result.starts_with("Success: Wrote"));
    assert_eq!(fs::read_to_string(path).unwrap(), "new");
}

#[tokio::test]
async fn write_tool_strict_mode_requires_prior_read_for_existing_files() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("existing.txt");
    fs::write(&path, "old").unwrap();
    let state = FileState::default();
    let write = WriteTool::new(tmp.path(), state.clone(), "strict");

    let rejected = write
        .execute(json!({"file_path": "existing.txt", "content": "new"}))
        .await
        .unwrap();
    assert!(rejected.contains("Read tool first"));
    assert_eq!(fs::read_to_string(&path).unwrap(), "old");

    let read = ReadTool::new(tmp.path(), state);
    read.execute(json!({"file_path": "existing.txt"})).await.unwrap();
    let accepted = write
        .execute(json!({"file_path": "existing.txt", "content": "new"}))
        .await
        .unwrap();
    assert!(accepted.starts_with("Success: Wrote"));
    assert_eq!(fs::read_to_string(path).unwrap(), "new");
}

#[tokio::test]
async fn ls_tool_lists_sorted_entries_and_applies_simple_ignore_patterns() {
    let tmp = TempDir::new().unwrap();
    fs::write(tmp.path().join("keep.txt"), "x").unwrap();
    fs::write(tmp.path().join("skip.log"), "x").unwrap();
    fs::create_dir(tmp.path().join("folder")).unwrap();
    let tool = LsTool::new(tmp.path());

    let result = tool
        .execute(json!({"path": ".", "ignore": ["*.log"]}))
        .await
        .unwrap();

    assert_eq!(result.lines().collect::<Vec<_>>(), vec!["folder/", "keep.txt"]);
}

#[tokio::test]
async fn edit_tool_rejects_ambiguous_match_unless_replace_all() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("code.txt");
    fs::write(&path, "x x x").unwrap();
    let tool = EditTool::new(tmp.path(), FileState::default(), "simple");

    let rejected = tool
        .execute(json!({
            "file_path": "code.txt",
            "old_string": "x",
            "new_string": "y"
        }))
        .await
        .unwrap();
    assert!(rejected.contains("appears 3 times"));
    assert_eq!(fs::read_to_string(&path).unwrap(), "x x x");

    let accepted = tool
        .execute(json!({
            "file_path": "code.txt",
            "old_string": "x",
            "new_string": "y",
            "replace_all": true
        }))
        .await
        .unwrap();
    assert!(accepted.contains("3 replacements"));
    assert_eq!(fs::read_to_string(path).unwrap(), "y y y");
}

#[tokio::test]
async fn multi_edit_tool_is_atomic_when_later_edit_fails() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("code.txt");
    fs::write(&path, "alpha beta").unwrap();
    let tool = MultiEditTool::new(tmp.path(), FileState::default(), "simple");

    let result = tool
        .execute(json!({
            "file_path": "code.txt",
            "edits": [
                {"old_string": "alpha", "new_string": "ALPHA"},
                {"old_string": "missing", "new_string": "MISSING"}
            ]
        }))
        .await
        .unwrap();

    assert!(result.contains("old_string not found"));
    assert_eq!(fs::read_to_string(path).unwrap(), "alpha beta");
}

#[tokio::test]
async fn diff_tool_shows_changes_from_first_observed_snapshot() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("code.py");
    fs::write(&path, "x = 1\n").unwrap();
    let state = FileState::default();
    let read = ReadTool::new(tmp.path(), state.clone());
    let edit = EditTool::new(tmp.path(), state.clone(), "simple");
    let diff = codeflow_rst::tools::DiffTool::new(tmp.path(), state);

    read.execute(json!({"file_path": "code.py"})).await.unwrap();
    edit.execute(json!({
        "file_path": "code.py",
        "old_string": "x = 1",
        "new_string": "x = 2"
    }))
    .await
    .unwrap();
    let result = diff.execute(json!({"file_path": "code.py"})).await.unwrap();

    assert!(result.contains("--- baseline/code.py"));
    assert!(result.contains("+++ current/code.py"));
    assert!(result.contains("-x = 1"));
    assert!(result.contains("+x = 2"));
}

#[tokio::test]
async fn revert_own_changes_restores_first_observed_snapshot() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("code.py");
    fs::write(&path, "x = 1\n").unwrap();
    let state = FileState::default();
    let read = ReadTool::new(tmp.path(), state.clone());
    let edit = EditTool::new(tmp.path(), state.clone(), "simple");
    let revert = RevertOwnChangesTool::new(tmp.path(), state);

    read.execute(json!({"file_path": "code.py"})).await.unwrap();
    edit
        .execute(json!({
            "file_path": "code.py",
            "old_string": "x = 1",
            "new_string": "x = 2"
        }))
        .await
        .unwrap();
    let result = revert.execute(json!({"file_path": "code.py"})).await.unwrap();

    assert!(result.contains("Reverted"));
    assert_eq!(fs::read_to_string(path).unwrap(), "x = 1\n");
}

#[tokio::test]
async fn revert_own_changes_deletes_file_created_during_session() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("created.txt");
    let state = FileState::default();
    let write = WriteTool::new(tmp.path(), state.clone(), "simple");
    let revert = RevertOwnChangesTool::new(tmp.path(), state);

    write
        .execute(json!({"file_path": "created.txt", "content": "new"}))
        .await
        .unwrap();
    let result = revert
        .execute(json!({"file_path": "created.txt"}))
        .await
        .unwrap();

    assert!(result.contains("deleting file"));
    assert!(!path.exists());
}

#[tokio::test]
async fn patch_apply_applies_unified_diff_and_tracks_baseline() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("code.py");
    fs::write(&path, "x = 1\n").unwrap();
    let state = FileState::default();
    let patch = r#"--- a/code.py
+++ b/code.py
@@ -1 +1 @@
-x = 1
+x = 2
"#;
    let tool = PatchApplyTool::new(tmp.path(), state.clone());
    let diff = codeflow_rst::tools::DiffTool::new(tmp.path(), state);

    let result = tool.execute(json!({"patch": patch})).await.unwrap();

    assert!(result.contains("Applied patch"));
    assert_eq!(fs::read_to_string(&path).unwrap(), "x = 2\n");
    let tracked = diff.execute(json!({"file_path": "code.py"})).await.unwrap();
    assert!(tracked.contains("-x = 1"));
    assert!(tracked.contains("+x = 2"));
}

#[tokio::test]
async fn patch_apply_respects_no_newline_marker() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("code.py");
    fs::write(&path, "x = 1").unwrap();
    let patch = r#"--- a/code.py
+++ b/code.py
@@ -1 +1 @@
-x = 1
+x = 2
\ No newline at end of file
"#;
    let tool = PatchApplyTool::new(tmp.path(), FileState::default());

    let result = tool.execute(json!({"patch": patch})).await.unwrap();

    assert!(result.contains("Applied patch"));
    assert_eq!(fs::read_to_string(path).unwrap(), "x = 2");
}

#[tokio::test]
async fn format_tool_formats_python_assignments() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("messy.py");
    fs::write(&path, "x=1\n").unwrap();
    let tool = FormatTool::new(tmp.path(), FileState::default());

    let result = tool
        .execute(json!({"file_path": path.display().to_string()}))
        .await
        .unwrap();

    assert!(result.contains("Formatted"));
    assert_eq!(fs::read_to_string(path).unwrap(), "x = 1\n");
}

#[tokio::test]
async fn format_tool_rejects_outside_workspace() {
    let tmp = TempDir::new().unwrap();
    let outside = tmp.path().parent().unwrap().join("outside.py");
    fs::write(&outside, "x=1\n").unwrap();
    let tool = FormatTool::new(tmp.path(), FileState::default());

    let result = tool
        .execute(json!({"file_path": outside.display().to_string()}))
        .await
        .unwrap();

    assert!(result.contains("outside the workspace"));
}

#[tokio::test]
async fn format_tool_rejects_relative_paths_like_python_tool() {
    let tmp = TempDir::new().unwrap();
    fs::write(tmp.path().join("messy.py"), "x=1\n").unwrap();
    let tool = FormatTool::new(tmp.path(), FileState::default());

    let result = tool
        .execute(json!({"file_path": "messy.py"}))
        .await
        .unwrap();

    assert!(result.contains("Path must be absolute"));
}

#[tokio::test]
async fn verify_tool_runs_explicit_command_and_records_status() {
    let tmp = TempDir::new().unwrap();
    let tool = VerifyTool::new(tmp.path(), 30_000);

    let result = tool
        .execute(json!({"command": "printf 42", "timeout": 30000}))
        .await
        .unwrap();

    assert!(result.contains("Verification: passed"));
    assert!(result.contains("42"));
    let status = tool.status();
    assert_eq!(status.last_status, "passed");
    assert_eq!(status.last_command, "printf 42");
}

#[tokio::test]
async fn builtin_verify_command_runs_registered_verify_tool() {
    let tmp = TempDir::new().unwrap();
    let runtime = build_runtime(codeflow_rst::config::Settings::default(), tmp.path()).unwrap();

    let execution = runtime
        .command_service
        .execute("/verify printf ok")
        .await;

    let result = execution.result.unwrap();
    assert!(result.success);
    assert!(result.message.contains("Verification: passed"));
    assert!(result.message.contains("ok"));
}

#[tokio::test]
async fn builtin_diff_command_reads_shared_file_tool_baseline() {
    let tmp = TempDir::new().unwrap();
    fs::write(tmp.path().join("code.py"), "x = 1\n").unwrap();
    let runtime = build_runtime(codeflow_rst::config::Settings::default(), tmp.path()).unwrap();

    runtime
        .tools
        .get("Read")
        .unwrap()
        .execute(json!({"file_path": "code.py"}))
        .await
        .unwrap();
    runtime
        .tools
        .get("Edit")
        .unwrap()
        .execute(json!({
            "file_path": "code.py",
            "old_string": "x = 1",
            "new_string": "x = 2"
        }))
        .await
        .unwrap();
    let execution = runtime.command_service.execute("/diff code.py").await;

    let result = execution.result.unwrap();
    assert!(result.success);
    assert!(result.message.contains("-x = 1"));
    assert!(result.message.contains("+x = 2"));
}

#[tokio::test]
async fn builtin_revert_command_runs_registered_revert_tool() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("code.py");
    fs::write(&path, "x = 1\n").unwrap();
    let runtime = build_runtime(codeflow_rst::config::Settings::default(), tmp.path()).unwrap();

    runtime
        .tools
        .get("Read")
        .unwrap()
        .execute(json!({"file_path": "code.py"}))
        .await
        .unwrap();
    runtime
        .tools
        .get("Edit")
        .unwrap()
        .execute(json!({
            "file_path": "code.py",
            "old_string": "x = 1",
            "new_string": "x = 2"
        }))
        .await
        .unwrap();
    let execution = runtime.command_service.execute("/revert code.py").await;

    let result = execution.result.unwrap();
    assert!(result.success);
    assert!(result.message.contains("Reverted"));
    assert_eq!(fs::read_to_string(path).unwrap(), "x = 1\n");
}

#[tokio::test]
async fn builtin_format_command_runs_registered_format_tool() {
    let tmp = TempDir::new().unwrap();
    let path = tmp.path().join("messy.py");
    fs::write(&path, "x=1\n").unwrap();
    let runtime = build_runtime(codeflow_rst::config::Settings::default(), tmp.path()).unwrap();

    let execution = runtime
        .command_service
        .execute(&format!("/format {}", path.display()))
        .await;

    let result = execution.result.unwrap();
    assert!(result.success);
    assert!(result.message.contains("Formatted"));
    assert_eq!(fs::read_to_string(path).unwrap(), "x = 1\n");
}

#[tokio::test]
async fn builtin_mention_command_loads_file_into_session_context() {
    let workspace = TempDir::new().unwrap();
    let history = TempDir::new().unwrap();
    let file_path = workspace.path().join("app.py");
    fs::write(&file_path, "print('hello')\n").unwrap();
    let runtime = build_runtime_with_history_dir(
        codeflow_rst::config::Settings::default(),
        workspace.path(),
        Some(history.path()),
    )
    .unwrap();

    let execution = runtime
        .command_service
        .execute(&format!("/mention {}", file_path.display()))
        .await;

    let result = execution.result.unwrap();
    assert!(result.success);
    assert!(result.message.contains("Mentioned 1 file"));
    let manager = runtime.session_manager.lock().unwrap();
    let session = manager.current_session().unwrap();
    assert_eq!(session.files.len(), 1);
    assert_eq!(session.files[0].path, file_path.display().to_string());
    assert_eq!(session.files[0].content, "print('hello')\n");
}

#[tokio::test]
async fn builtin_mention_command_expands_directories_and_skips_hidden_children() {
    let workspace = TempDir::new().unwrap();
    fs::create_dir_all(workspace.path().join("src/.hidden")).unwrap();
    fs::write(workspace.path().join("src/a.py"), "a=1\n").unwrap();
    fs::write(workspace.path().join("src/.hidden/b.py"), "b=1\n").unwrap();
    let runtime = build_runtime(codeflow_rst::config::Settings::default(), workspace.path()).unwrap();

    let execution = runtime
        .command_service
        .execute(&format!("/mention {}", workspace.path().join("src").display()))
        .await;

    let result = execution.result.unwrap();
    assert!(result.success);
    assert!(result.message.contains("Mentioned 1 file"));
    assert!(result.message.contains("a.py"));
    assert!(!result.message.contains("b.py"));
}

#[tokio::test]
async fn headless_result_executes_slash_commands_without_exiting_process() {
    let result = run_headless_result(codeflow_rst::config::Settings::default(), "/tools")
        .await
        .unwrap();

    assert!(result.success);
    assert_eq!(result.exit_code, 0);
    assert!(result.content.contains("Available tools:"));
    assert!(result.content.contains("TodoWrite"));
}

#[tokio::test]
async fn headless_agent_errors_are_saved_to_python_compatible_session_history() {
    let workspace = TempDir::new().unwrap();
    let history = TempDir::new().unwrap();
    let mut runtime = build_runtime_with_history_dir(
        codeflow_rst::config::Settings::default(),
        workspace.path(),
        Some(history.path()),
    )
    .unwrap();

    let result = run_headless_with_runtime(&mut runtime, "hello agent")
        .await
        .unwrap();

    assert!(!result.success);
    assert!(result.error.contains("No model selected"));
    let sessions = runtime
        .session_manager
        .lock()
        .unwrap()
        .list_sessions()
        .unwrap();
    assert_eq!(sessions.len(), 1);
    assert_eq!(sessions[0].message_count, 2);

    let session_path = history.path().join(format!("{}.json", sessions[0].id));
    let raw = fs::read_to_string(session_path).unwrap();
    assert!(raw.contains("\"role\": \"user\""));
    assert!(raw.contains("hello agent"));
    assert!(raw.contains("Error: No model selected"));
}

#[tokio::test]
async fn sessions_command_lists_saved_sessions_from_shared_manager() {
    let workspace = TempDir::new().unwrap();
    let history = TempDir::new().unwrap();
    let mut runtime = build_runtime_with_history_dir(
        codeflow_rst::config::Settings::default(),
        workspace.path(),
        Some(history.path()),
    )
    .unwrap();
    run_headless_with_runtime(&mut runtime, "session prompt")
        .await
        .unwrap();

    let execution = runtime.command_service.execute("/sessions").await;

    let result = execution.result.unwrap();
    assert!(result.success);
    assert!(result.message.contains("Saved sessions:"));
    assert!(result.message.contains("session prompt"));
    assert!(result.message.contains("(2 messages)"));
}

#[tokio::test]
async fn export_command_writes_current_session_markdown() {
    let workspace = TempDir::new().unwrap();
    let history = TempDir::new().unwrap();
    let runtime = build_runtime_with_history_dir(
        codeflow_rst::config::Settings::default(),
        workspace.path(),
        Some(history.path()),
    )
    .unwrap();
    {
        let mut manager = runtime.session_manager.lock().unwrap();
        manager.add_message("user", "export me", "chat", None, None, None);
        manager.add_message("assistant", "exported", "chat", None, None, None);
        manager.save_current(None).unwrap();
    }
    let export_path = workspace.path().join("session.md");

    let execution = runtime
        .command_service
        .execute(&format!("/export {}", export_path.display()))
        .await;

    let result = execution.result.unwrap();
    assert!(result.success);
    assert!(result.message.contains("Exported session"));
    let markdown = fs::read_to_string(export_path).unwrap();
    assert!(markdown.contains("# CodeFlow Session Export"));
    assert!(markdown.contains("### User"));
    assert!(markdown.contains("export me"));
    assert!(markdown.contains("### Assistant"));
    assert!(markdown.contains("exported"));
}

#[test]
fn parses_chat_completion_tool_calls() {
    let body = json!({
        "choices": [{
            "finish_reason": "tool_calls",
            "message": {
                "content": "Need to read",
                "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {
                        "name": "Read",
                        "arguments": "{\"file_path\":\"Cargo.toml\"}"
                    }
                }]
            }
        }]
    });

    let response = OpenAiClient::parse_chat_completion_response(&body).unwrap();

    assert_eq!(response.content, "Need to read");
    assert_eq!(response.finish_reason.as_deref(), Some("tool_calls"));
    assert_eq!(response.tool_calls[0].name, "Read");
    assert_eq!(response.tool_calls[0].arguments, "{\"file_path\":\"Cargo.toml\"}");
    assert_eq!(response.raw_tool_calls.len(), 1);
}

#[test]
fn parses_responses_api_messages_and_function_calls() {
    let body = json!({
        "status": "completed",
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": "Hello"}]
            },
            {
                "type": "function_call",
                "call_id": "call-1",
                "name": "Grep",
                "arguments": "{\"pattern\":\"fn\"}"
            }
        ]
    });

    let response = OpenAiClient::parse_responses_response(&body).unwrap();

    assert_eq!(response.content, "Hello");
    assert_eq!(response.finish_reason.as_deref(), Some("completed"));
    assert_eq!(response.tool_calls[0].id, "call-1");
    assert_eq!(response.tool_calls[0].name, "Grep");
}

#[tokio::test]
async fn agent_process_response_executes_tool_calls_and_appends_tool_results() {
    let tmp = TempDir::new().unwrap();
    fs::write(tmp.path().join("note.txt"), "hello\n").unwrap();
    let mut registry = ToolRegistry::new();
    registry.register(ReadTool::new(tmp.path(), FileState::default()));
    let mut agent = Agent::with_tools(registry, Some(30_000));
    agent.push_user_message("read note");

    let result = agent
        .process_response(ModelResponse {
            content: "Reading file".to_string(),
            raw_tool_calls: vec![chat_tool_call_value(
                "call-1",
                "Read",
                "{\"file_path\":\"note.txt\"}",
            )],
            tool_calls: vec![codeflow_rst::agent::tool_execution::ToolCall {
                id: "call-1".to_string(),
                name: "Read".to_string(),
                arguments: "{\"file_path\":\"note.txt\"}".to_string(),
            }],
            finish_reason: Some("tool_calls".to_string()),
        })
        .await
        .unwrap();

    assert_eq!(result.content, "Reading file");
    assert_eq!(result.tool_results.len(), 1);
    assert!(result.tool_results[0].contains("hello"));
    assert_eq!(agent.messages().len(), 3);
    assert_eq!(agent.messages()[1].role, "assistant");
    assert_eq!(agent.messages()[2].role, "tool");
    assert_eq!(agent.messages()[2].tool_call_id.as_deref(), Some("call-1"));
}

#[tokio::test]
async fn agent_process_loop_continues_after_tool_results() {
    let tmp = TempDir::new().unwrap();
    fs::write(tmp.path().join("note.txt"), "hello from file\n").unwrap();
    let mut registry = ToolRegistry::new();
    registry.register(ReadTool::new(tmp.path(), FileState::default()));
    let mut agent = Agent::with_tools(registry, Some(30_000));
    let responder = ScriptedResponder::new(vec![
        ModelResponse {
            content: "I will inspect the file.".to_string(),
            raw_tool_calls: vec![chat_tool_call_value(
                "call-1",
                "Read",
                "{\"file_path\":\"note.txt\"}",
            )],
            tool_calls: vec![codeflow_rst::agent::tool_execution::ToolCall {
                id: "call-1".to_string(),
                name: "Read".to_string(),
                arguments: "{\"file_path\":\"note.txt\"}".to_string(),
            }],
            finish_reason: Some("tool_calls".to_string()),
        },
        ModelResponse {
            content: "The file says hello from file.".to_string(),
            tool_calls: vec![],
            raw_tool_calls: vec![],
            finish_reason: Some("stop".to_string()),
        },
    ]);

    let result = agent
        .process_loop(&responder, "please read note.txt", 5)
        .await
        .unwrap();

    assert!(result.content.contains("I will inspect the file."));
    assert!(result.content.contains("The file says hello from file."));
    assert_eq!(result.tool_results.len(), 1);
    assert!(result.tool_results[0].contains("hello from file"));
    assert_eq!(agent.messages().len(), 4);
    assert_eq!(agent.messages()[0].role, "user");
    assert_eq!(agent.messages()[1].role, "assistant");
    assert_eq!(agent.messages()[2].role, "tool");
    assert_eq!(agent.messages()[3].role, "assistant");
    let seen_messages = responder.seen_messages();
    assert_eq!(seen_messages.len(), 2);
    assert_eq!(seen_messages[1].last().unwrap().role, "tool");
}

#[derive(Clone)]
struct ScriptedResponder {
    responses: Arc<Mutex<Vec<ModelResponse>>>,
    seen: Arc<Mutex<Vec<Vec<ChatMessage>>>>,
}

impl ScriptedResponder {
    fn new(responses: Vec<ModelResponse>) -> Self {
        Self {
            responses: Arc::new(Mutex::new(responses.into_iter().rev().collect())),
            seen: Arc::new(Mutex::new(Vec::new())),
        }
    }

    fn seen_messages(&self) -> Vec<Vec<ChatMessage>> {
        self.seen.lock().unwrap().clone()
    }
}

#[async_trait]
impl ModelResponder for ScriptedResponder {
    async fn complete_messages(
        &self,
        messages: &[ChatMessage],
        _tools: Option<&[serde_json::Value]>,
    ) -> anyhow::Result<ModelResponse> {
        self.seen.lock().unwrap().push(messages.to_vec());
        self.responses
            .lock()
            .unwrap()
            .pop()
            .ok_or_else(|| anyhow::anyhow!("No scripted response left"))
    }

    async fn stream_messages(
        &self,
        messages: &[ChatMessage],
        tools: Option<&[serde_json::Value]>,
    ) -> anyhow::Result<Vec<StreamChunk>> {
        let response = self.complete_messages(messages, tools).await?;
        Ok(vec![StreamChunk {
            content: response.content,
            reasoning_content: String::new(),
            tool_call: None,
            tool_calls: if response.tool_calls.is_empty() {
                None
            } else {
                Some(response.raw_tool_calls.iter().map(|tc| {
                    serde_json::json!({
                        "id": tc.get("id").and_then(Value::as_str).unwrap_or_default(),
                        "type": "function",
                        "function": {
                            "name": tc.get("function").and_then(|f| f.get("name")).and_then(Value::as_str).unwrap_or_default(),
                            "arguments": tc.get("function").and_then(|f| f.get("arguments")).and_then(Value::as_str).unwrap_or_default(),
                        }
                    })
                }).collect())
            },
            finish_reason: response.finish_reason.clone(),
            usage: None,
        }])
    }
}

#[tokio::test]
async fn bash_tool_blocks_dangerous_commands() {
    let tool = BashTool::new(30_000, vec!["mkfs".to_string()]);
    let result = tool
        .execute(json!({"command": "rm -rf /"}))
        .await
        .unwrap();

    assert!(result.starts_with("Error: Command blocked for safety"));
}

#[tokio::test]
async fn grep_tool_finds_content_matches() {
    let tmp = TempDir::new().unwrap();
    fs::write(tmp.path().join("a.txt"), "alpha\nbeta\n").unwrap();
    fs::write(tmp.path().join("b.txt"), "gamma\n").unwrap();
    let tool = GrepTool::new(tmp.path());

    let result = tool
        .execute(json!({
            "pattern": "beta",
            "output_mode": "content",
            "line_numbers": true
        }))
        .await
        .unwrap();

    assert!(result.contains("a.txt:2:beta"));
    assert!(!result.contains("b.txt"));
}
