use std::collections::HashSet;

use async_trait::async_trait;
use codeflow_rst::agent::tool_execution::{
    ToolCall, aggregate_tool_call_chunks, parse_tool_arguments, run_tool, run_tool_batch,
};
use codeflow_rst::commands::{
    CommandRegistry, CommandService, CommandSpec, StaticCommand,
};
use codeflow_rst::tools::{Tool, ToolRegistry};
use serde_json::{Value, json};

#[test]
fn command_registry_parses_quoted_args_like_shell() {
    let registry = CommandRegistry::new();

    let (name, args) = registry.parse(r#"/mention "src/main.rs" --flag"#);

    assert_eq!(name.as_deref(), Some("mention"));
    assert_eq!(args, vec!["src/main.rs", "--flag"]);
}

#[tokio::test]
async fn command_service_resolves_aliases_and_unique_prefixes() {
    let mut spec = CommandSpec::new("models", "List models");
    spec.aliases = vec!["model".to_string()];
    spec.category = "Model".to_string();
    let mut registry = CommandRegistry::new();
    registry.register(StaticCommand::new(spec, "models output"));
    let service = CommandService::new(registry);

    let alias = service.execute("/model").await;
    assert_eq!(alias.command_name.as_deref(), Some("models"));
    assert_eq!(alias.result.unwrap().message, "models output");

    let prefix = service.execute("/mod").await;
    assert_eq!(prefix.command_name.as_deref(), Some("models"));
    assert_eq!(prefix.input_name.as_deref(), Some("mod"));
}

#[tokio::test]
async fn command_service_returns_available_commands_for_empty_command() {
    let mut registry = CommandRegistry::new();
    registry.register(StaticCommand::new(
        CommandSpec::new("help", "Show help"),
        "help output",
    ));
    let service = CommandService::new(registry);

    let execution = service.execute("/").await;

    assert!(execution.result.unwrap().message.contains("Available commands"));
}

#[test]
fn aggregate_tool_call_chunks_concatenates_arguments_by_index() {
    let chunks = vec![
        json!({"index": 0, "id": "call-1", "name": "Echo", "arguments": "{\"text\""}),
        json!({"index": 0, "arguments": ":\"hi\"}"}),
        json!({"index": 1, "id": "call-2", "name": "Echo", "arguments": "{}"}),
    ];

    let calls = aggregate_tool_call_chunks(&chunks);

    assert_eq!(calls.len(), 2);
    assert_eq!(calls[0].arguments, "{\"text\":\"hi\"}");
    assert_eq!(calls[1].id, "call-2");
}

#[test]
fn parse_tool_arguments_requires_json_object() {
    assert!(parse_tool_arguments("Echo", Some("{\"text\":\"hi\"")).is_err());
    assert_eq!(
        parse_tool_arguments("Echo", Some("[1,2]")).unwrap_err(),
        "Error: Tool arguments must be a JSON object, got list"
    );
}

#[tokio::test]
async fn run_tool_checks_allowed_tools_and_unknown_tools() {
    let registry = ToolRegistry::new();
    let call = ToolCall {
        id: "call-1".to_string(),
        name: "Echo".to_string(),
        arguments: "{}".to_string(),
    };
    let allowed = HashSet::from(["Other".to_string()]);

    assert_eq!(
        run_tool(&call, &registry, Some(&allowed), None).await,
        "Error: Tool 'Echo' is not allowed for this request"
    );
    assert_eq!(
        run_tool(&call, &registry, None, None).await,
        "Error: Unknown tool: Echo"
    );
}

#[tokio::test]
async fn run_tool_batch_preserves_model_order() {
    let mut registry = ToolRegistry::new();
    registry.register(EchoTool);
    let calls = vec![
        ToolCall {
            id: "call-1".to_string(),
            name: "Echo".to_string(),
            arguments: "{\"text\":\"first\"}".to_string(),
        },
        ToolCall {
            id: "call-2".to_string(),
            name: "Echo".to_string(),
            arguments: "{\"text\":\"second\"}".to_string(),
        },
    ];

    let results = run_tool_batch(&calls, &registry, Some(30_000)).await;

    assert_eq!(results, vec!["first", "second"]);
}

struct EchoTool;

#[async_trait]
impl Tool for EchoTool {
    fn name(&self) -> &str {
        "Echo"
    }

    fn description(&self) -> &str {
        "Echo text"
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> anyhow::Result<String> {
        Ok(args
            .get("text")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .to_string())
    }
}
