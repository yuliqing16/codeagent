pub mod cache;
mod client;
pub mod retry;
pub mod stream_parser;

pub use client::{ChatMessage, ModelResponse, OpenAiClient};

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct ModelInfo {
    pub id: String,
    pub owned_by: String,
    pub endpoint_id: String,
    pub endpoint_name: String,
    pub raw_id: String,
    pub protocol: String,
}

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct TokenUsage {
    pub input_tokens: u64,
    pub output_tokens: u64,
    pub cached_input_tokens: u64,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct StreamChunk {
    pub content: String,
    pub reasoning_content: String,
    pub tool_call: Option<serde_json::Value>,
    pub tool_calls: Option<Vec<serde_json::Value>>,
    pub finish_reason: Option<String>,
    pub usage: Option<TokenUsage>,
}
