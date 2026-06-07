//! Streaming response parser for both Chat Completions and Responses protocols.

use anyhow::{Context, Result};
use serde_json::Value;

use crate::agent::tool_execution::ToolCall;
use crate::model::{StreamChunk, TokenUsage};

/// Parse a SSE stream line into a StreamChunk.
/// Handles both Chat Completions and Responses API formats.
pub fn parse_stream_line(line: &str) -> Result<Option<StreamChunk>> {
    let line = line.trim();
    if line.is_empty() {
        return Ok(None);
    }
    if line == "data: [DONE]" {
        return Ok(Some(StreamChunk {
            finish_reason: Some("stop".to_string()),
            ..StreamChunk::default()
        }));
    }
    let data = line.strip_prefix("data: ").unwrap_or(line);
    if data.starts_with('[') || data.starts_with(": ") {
        return Ok(None);
    }

    let body: Value = serde_json::from_str(data)
        .with_context(|| format!("Invalid SSE data: {data}"))?;

    // Detect protocol from response structure
    if body.get("output").is_some() || body.get("type").is_some() {
        parse_responses_stream_chunk(&body)
    } else {
        parse_chat_stream_chunk(&body)
    }
}

fn parse_chat_stream_chunk(body: &Value) -> Result<Option<StreamChunk>> {
    let choice = match body.get("choices").and_then(Value::as_array).and_then(|c| c.first()) {
        Some(c) => c,
        None => return Ok(None),
    };

    let delta = choice.get("delta").unwrap_or(choice);
    let content = delta
        .get("content")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_string();

    let reasoning_content = delta
        .get("reasoning_content")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_string();

    let finish_reason = choice
        .get("finish_reason")
        .and_then(Value::as_str)
        .map(ToString::to_string);

    let tool_call = delta.get("tool_calls").and_then(Value::as_array).and_then(|a| a.first()).cloned();
    let tool_calls = delta.get("tool_calls").and_then(Value::as_array).cloned();

    let usage = body.get("usage").and_then(parse_usage);

    Ok(Some(StreamChunk {
        content,
        reasoning_content,
        tool_call,
        tool_calls,
        finish_reason,
        usage,
    }))
}

fn parse_responses_stream_chunk(body: &Value) -> Result<Option<StreamChunk>> {
    let event_type = body.get("type").and_then(Value::as_str).unwrap_or_default();

    match event_type {
        "response.output_item.added" | "response.output_text.delta" => {
            let content = body
                .get("delta")
                .or_else(|| body.get("content"))
                .and_then(Value::as_str)
                .unwrap_or_default()
                .to_string();
            Ok(Some(StreamChunk {
                content,
                ..StreamChunk::default()
            }))
        }
        "response.function_call_arguments.delta" => {
            let arguments = body
                .get("delta")
                .and_then(Value::as_str)
                .unwrap_or_default()
                .to_string();
            let call_id = body
                .get("call_id")
                .or_else(|| body.get("id"))
                .and_then(Value::as_str)
                .unwrap_or_default()
                .to_string();
            let name = body
                .get("name")
                .and_then(Value::as_str)
                .unwrap_or_default()
                .to_string();
            Ok(Some(StreamChunk {
                tool_call: Some(serde_json::json!({
                    "id": call_id,
                    "name": name,
                    "arguments": arguments,
                })),
                ..StreamChunk::default()
            }))
        }
        "response.completed" => {
            let usage = body.get("response").and_then(|r| r.get("usage")).and_then(parse_usage);
            Ok(Some(StreamChunk {
                finish_reason: Some("stop".to_string()),
                usage,
                ..StreamChunk::default()
            }))
        }
        _ => Ok(None),
    }
}

fn parse_usage(usage: &Value) -> Option<TokenUsage> {
    Some(TokenUsage {
        input_tokens: usage.get("prompt_tokens").or_else(|| usage.get("input_tokens")).and_then(Value::as_u64).unwrap_or(0),
        output_tokens: usage.get("completion_tokens").or_else(|| usage.get("output_tokens")).and_then(Value::as_u64).unwrap_or(0),
        cached_input_tokens: usage.get("prompt_tokens_details")
            .and_then(|d| d.get("cached_tokens"))
            .or_else(|| usage.get("cached_input_tokens"))
            .and_then(Value::as_u64)
            .unwrap_or(0),
    })
}

/// Aggregate streaming tool call chunks into final ToolCalls.
pub fn aggregate_stream_tool_calls(chunks: &[Value]) -> Vec<ToolCall> {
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
        // Chat format: arguments inside function object
        if let Some(function) = chunk.get("function") {
            if let Some(name) = function.get("name").and_then(Value::as_str) {
                current.name = name.to_string();
            }
            if let Some(arguments) = function.get("arguments").and_then(Value::as_str) {
                current.arguments.push_str(arguments);
            }
        }
    }
    aggregated
        .into_values()
        .filter(|call| !call.id.is_empty() && !call.name.is_empty())
        .collect()
}
