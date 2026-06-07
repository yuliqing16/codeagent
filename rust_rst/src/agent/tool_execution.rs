use anyhow::Result;
use futures_util::future::join_all;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use tokio::time::{Duration, timeout};

use crate::tools::ToolRegistry;

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct ToolCall {
    pub id: String,
    pub name: String,
    pub arguments: String,
}

pub fn aggregate_tool_call_chunks(chunks: &[Value]) -> Vec<ToolCall> {
    let mut aggregated = std::collections::BTreeMap::<u64, ToolCall>::new();
    for chunk in chunks {
        let index = chunk.get("index").and_then(Value::as_u64).unwrap_or(0);
        let current = aggregated.entry(index).or_default();
        if let Some(id) = chunk.get("id").and_then(Value::as_str) {
            current.id = id.to_string();
        }
        if let Some(name) = chunk.get("name").and_then(Value::as_str) {
            current.name = name.to_string();
        }
        if let Some(arguments) = chunk.get("arguments").and_then(Value::as_str) {
            current.arguments.push_str(arguments);
        }
    }
    aggregated
        .into_values()
        .filter(|call| !call.id.is_empty() && !call.name.is_empty())
        .collect()
}

pub fn parse_tool_arguments(name: &str, args: Option<&str>) -> std::result::Result<Value, String> {
    let value = match args {
        Some(args) if !args.is_empty() => serde_json::from_str::<Value>(args)
            .map_err(|_| format!("Error: Invalid JSON arguments for {name}: {args}"))?,
        _ => Value::Object(Map::new()),
    };
    if !value.is_object() {
        return Err(format!(
            "Error: Tool arguments must be a JSON object, got {}",
            json_type_name(&value)
        ));
    }
    Ok(value)
}

pub async fn run_tool(
    tool_call: &ToolCall,
    tool_registry: &ToolRegistry,
    allowed_tools: Option<&[String]>,
    default_timeout_ms: Option<u64>,
) -> String {
    if allowed_tools.is_some_and(|allowed| !allowed.contains(&tool_call.name)) {
        return format!("Error: Tool '{}' is not allowed for this request", tool_call.name);
    }
    let args = match parse_tool_arguments(&tool_call.name, Some(&tool_call.arguments)) {
        Ok(args) => args,
        Err(error) => return error,
    };
    let Some(tool) = tool_registry.get(&tool_call.name) else {
        return format!("Error: Unknown tool: {}", tool_call.name);
    };

    let future = tool.execute(args);
    let result: Result<String> = if let Some(timeout_ms) = default_timeout_ms.filter(|value| *value > 0) {
        match timeout(Duration::from_millis(timeout_ms), future).await {
            Ok(result) => result,
            Err(_) => return format!("Error: Tool '{}' timed out after {timeout_ms}ms", tool_call.name),
        }
    } else {
        future.await
    };
    match result {
        Ok(result) => result,
        Err(error) => format!("Error: {error}"),
    }
}

pub async fn run_tool_batch(
    tool_calls: &[ToolCall],
    tool_registry: &ToolRegistry,
    allowed_tools: Option<&[String]>,
    default_timeout_ms: Option<u64>,
) -> Vec<String> {
    let mut results = vec![String::new(); tool_calls.len()];
    let mut parallel_group = Vec::<(usize, ToolCall)>::new();

    for (index, call) in tool_calls.iter().cloned().enumerate() {
        let args = parse_tool_arguments(&call.name, Some(&call.arguments));
        let parallel_safe = tool_registry
            .get(&call.name)
            .is_some_and(|tool| tool.read_only() && args.is_ok());
        if parallel_safe {
            parallel_group.push((index, call));
            continue;
        }

        flush_parallel_group(
            &mut parallel_group,
            &mut results,
            tool_registry,
            allowed_tools,
            default_timeout_ms,
        )
        .await;
        results[index] = run_tool(&call, tool_registry, allowed_tools, default_timeout_ms).await;
    }

    flush_parallel_group(
        &mut parallel_group,
        &mut results,
        tool_registry,
        allowed_tools,
        default_timeout_ms,
    )
    .await;
    results
}

async fn flush_parallel_group(
    parallel_group: &mut Vec<(usize, ToolCall)>,
    results: &mut [String],
    tool_registry: &ToolRegistry,
    allowed_tools: Option<&[String]>,
    default_timeout_ms: Option<u64>,
) {
    if parallel_group.is_empty() {
        return;
    }
    let group = std::mem::take(parallel_group);
    let futures = group
        .iter()
        .map(|(_, call)| run_tool(call, tool_registry, allowed_tools, default_timeout_ms));
    let group_results = join_all(futures).await;
    for ((index, _), result) in group.into_iter().zip(group_results) {
        results[index] = result;
    }
}

fn json_type_name(value: &Value) -> &'static str {
    match value {
        Value::Null => "NoneType",
        Value::Bool(_) => "bool",
        Value::Number(_) => "int",
        Value::String(_) => "str",
        Value::Array(_) => "list",
        Value::Object(_) => "dict",
    }
}
