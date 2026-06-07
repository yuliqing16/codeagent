use std::sync::Arc;

use anyhow::{Context, Result, bail};
use futures_util::StreamExt;
use reqwest::header::{AUTHORIZATION, HeaderMap, HeaderValue, USER_AGENT};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};
use tokio::sync::mpsc;
use tokio::task::JoinHandle;

use crate::config::{ModelEndpointSettings, ModelProtocol, RetrySettings};
use crate::model::stream_parser::{aggregate_stream_tool_calls, parse_stream_line};
use crate::model::ModelInfo;
use crate::model::{StreamChunk, TokenUsage};
use crate::agent::tool_execution::ToolCall;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ChatMessage {
    pub role: String,
    pub content: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub tool_call_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub tool_calls: Option<Vec<Value>>,
}

impl ChatMessage {
    pub fn text(role: impl Into<String>, content: impl Into<String>) -> Self {
        Self {
            role: role.into(),
            content: Value::String(content.into()),
            tool_call_id: None,
            tool_calls: None,
        }
    }

    pub fn assistant_with_tool_calls(content: impl Into<String>, tool_calls: Vec<Value>) -> Self {
        Self {
            role: "assistant".to_string(),
            content: Value::String(content.into()),
            tool_call_id: None,
            tool_calls: Some(tool_calls),
        }
    }

    pub fn tool_result(call_id: impl Into<String>, content: impl Into<String>) -> Self {
        Self {
            role: "tool".to_string(),
            content: Value::String(content.into()),
            tool_call_id: Some(call_id.into()),
            tool_calls: None,
        }
    }
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct ModelResponse {
    pub content: String,
    pub tool_calls: Vec<ToolCall>,
    pub raw_tool_calls: Vec<Value>,
    pub finish_reason: Option<String>,
}

#[derive(Clone)]
pub struct OpenAiClient {
    pub base_url: String,
    pub api_key: String,
    pub current_model: String,
    pub request_params: Map<String, Value>,
    pub endpoints: Vec<ModelEndpointSettings>,
    pub current_endpoint: String,
    pub retry_settings: RetrySettings,
    client: reqwest::Client,
}

impl OpenAiClient {
    pub fn new(
        base_url: impl Into<String>,
        api_key: impl Into<String>,
        retry_settings: RetrySettings,
        request_params: Map<String, Value>,
        endpoints: Vec<ModelEndpointSettings>,
        current_endpoint: impl Into<String>,
    ) -> Result<Self> {
        let base_url = Self::normalize_base_url(&base_url.into());
        let api_key = api_key.into();
        let current_endpoint = current_endpoint.into();
        let endpoints = if endpoints.is_empty() {
            vec![ModelEndpointSettings {
                id: current_endpoint.clone(),
                base_url: base_url.clone(),
                api_key: api_key.clone(),
                request_params: request_params.clone(),
                ..ModelEndpointSettings::default()
            }]
        } else {
            endpoints
        };

        let client = reqwest::Client::builder()
            .timeout(std::time::Duration::from_secs(300))
            .connect_timeout(std::time::Duration::from_secs(30))
            .user_agent(format!("codeflow-rst/{}", crate::VERSION))
            .build()?;

        let mut result = Self {
            base_url,
            api_key,
            current_model: String::new(),
            request_params,
            endpoints,
            current_endpoint,
            retry_settings,
            client,
        };
        result.apply_active_endpoint();
        Ok(result)
    }

    pub fn set_current_model(&mut self, model: impl Into<String>) {
        self.current_model = model.into();
        if let (Some(endpoint_id), _) = self.split_model_reference(&self.current_model) {
            self.set_current_endpoint(&endpoint_id);
        }
    }

    pub fn set_current_endpoint(&mut self, endpoint_id: &str) {
        let has_enabled = !self.enabled_endpoints().is_empty();
        if self
            .endpoint_by_id(endpoint_id)
            .is_some_and(|endpoint| endpoint.enabled || !has_enabled)
        {
            self.current_endpoint = endpoint_id.to_string();
            self.apply_active_endpoint();
        }
    }

    pub fn endpoint_by_id(&self, endpoint_id: &str) -> Option<&ModelEndpointSettings> {
        self.endpoints
            .iter()
            .find(|endpoint| endpoint.id == endpoint_id)
    }

    pub fn enabled_endpoints(&self) -> Vec<&ModelEndpointSettings> {
        self.endpoints
            .iter()
            .filter(|endpoint| endpoint.enabled)
            .collect()
    }

    pub fn active_endpoint(&self) -> Option<&ModelEndpointSettings> {
        let enabled = self.enabled_endpoints();
        self.endpoint_by_id(&self.current_endpoint)
            .filter(|endpoint| endpoint.enabled || enabled.is_empty())
            .or_else(|| enabled.first().copied())
            .or_else(|| self.endpoints.first())
    }

    pub fn normalize_base_url(url: &str) -> String {
        let mut url = url.trim().trim_end_matches('/').to_string();
        if url.ends_with("/v1") {
            url.truncate(url.len() - 3);
        }
        url
    }

    pub fn split_model_reference(&self, model: &str) -> (Option<String>, String) {
        let Some((endpoint_id, raw_model)) = model.split_once('/') else {
            return (None, model.to_string());
        };
        if self.endpoint_by_id(endpoint_id).is_some() {
            (Some(endpoint_id.to_string()), raw_model.to_string())
        } else {
            (None, model.to_string())
        }
    }

    pub fn resolve_endpoint_and_model(
        &self,
        model: Option<&str>,
    ) -> Result<(ModelEndpointSettings, String, String)> {
        let selected_model = model.unwrap_or(&self.current_model);
        if selected_model.is_empty() {
            bail!("No model selected");
        }

        let (endpoint_id, mut raw_model) = self.split_model_reference(selected_model);
        let mut endpoint = endpoint_id
            .as_deref()
            .and_then(|id| self.endpoint_by_id(id))
            .or_else(|| self.active_endpoint())
            .cloned()
            .context("No model endpoint selected")?;

        if !endpoint.enabled && !self.enabled_endpoints().is_empty() {
            endpoint = self
                .active_endpoint()
                .cloned()
                .context("No enabled model endpoint selected")?;
            if !endpoint.default_model.is_empty() {
                raw_model = endpoint.default_model.clone();
            }
        }

        let selected = if endpoint_id.is_some() {
            format!("{}/{}", endpoint.id, raw_model)
        } else {
            selected_model.to_string()
        };
        Ok((endpoint, raw_model, selected))
    }

    pub async fn list_models(&self) -> Result<Vec<ModelInfo>> {
        let mut endpoints = self.enabled_endpoints();
        if endpoints.is_empty() {
            if let Some(active) = self.active_endpoint() {
                endpoints.push(active);
            }
        }
        let prefix = endpoints.len() > 1 || endpoints.iter().any(|endpoint| endpoint.id != "default");
        let mut models = Vec::new();
        let mut first_error = None;

        for endpoint in endpoints {
            match self.list_models_for_endpoint(endpoint, prefix).await {
                Ok(mut items) => models.append(&mut items),
                Err(error) => {
                    if first_error.is_none() {
                        first_error = Some(error);
                    }
                }
            }
        }

        if models.is_empty() {
            if let Some(error) = first_error {
                return Err(error);
            }
        }
        Ok(models)
    }

    pub fn chat_payload(
        &self,
        endpoint: &ModelEndpointSettings,
        model: &str,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
        stream: bool,
    ) -> Value {
        let mut payload = Map::new();
        payload.insert("model".to_string(), Value::String(model.to_string()));
        payload.insert("messages".to_string(), json!(messages));
        if stream {
            payload.insert("stream".to_string(), Value::Bool(true));
        }

        let mut stream_options_configured = false;
        for (key, value) in self.request_params_for(endpoint) {
            if ["model", "messages", "input", "stream", "tools"].contains(&key.as_str()) {
                continue;
            }
            if stream && key == "stream_options" {
                stream_options_configured = true;
            }
            payload.insert(key, value);
        }

        if stream {
            if !stream_options_configured {
                payload.insert("stream_options".to_string(), json!({"include_usage": true}));
            } else if let Some(Value::Object(stream_options)) = payload.get_mut("stream_options") {
                stream_options
                    .entry("include_usage".to_string())
                    .or_insert(Value::Bool(true));
            }
        }
        if let Some(tools) = tools {
            if !tools.is_empty() {
                payload.insert("tools".to_string(), Value::Array(tools.to_vec()));
            }
        }
        Value::Object(payload)
    }

    pub fn responses_payload(
        &self,
        endpoint: &ModelEndpointSettings,
        model: &str,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
        stream: bool,
    ) -> Value {
        let mut payload = Map::new();
        payload.insert("model".to_string(), Value::String(model.to_string()));
        payload.insert("input".to_string(), Value::Array(messages_to_responses_input(messages)));
        if stream {
            payload.insert("stream".to_string(), Value::Bool(true));
        }
        for (key, value) in self.request_params_for(endpoint) {
            if ["model", "messages", "input", "stream", "tools", "stream_options"]
                .contains(&key.as_str())
            {
                continue;
            }
            payload.insert(key, value);
        }
        if let Some(tools) = tools {
            if !tools.is_empty() {
                payload.insert("tools".to_string(), Value::Array(tools_to_responses_tools(tools)));
            }
        }
        Value::Object(payload)
    }

    /// Stream chat completions, parsing SSE lines into StreamChunks.
    /// Aggregates partial tool calls and returns the final result as a Vec<StreamChunk>.
    pub async fn stream_chat_chunks(
        &self,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
        model: Option<&str>,
    ) -> Result<(Vec<StreamChunk>, ModelResponse)> {
        let (endpoint, raw_model, _) = self.resolve_endpoint_and_model(model)?;
        let base_url = Self::normalize_base_url(&endpoint.base_url);
        let (url, payload) = match endpoint.protocol {
            ModelProtocol::Chat => (
                format!("{base_url}/v1/chat/completions"),
                self.chat_payload(&endpoint, &raw_model, messages, tools, true),
            ),
            ModelProtocol::Responses => (
                format!("{base_url}/v1/responses"),
                self.responses_payload(&endpoint, &raw_model, messages, tools, true),
            ),
        };

        let response = self
            .client
            .post(url)
            .headers(self.auth_headers(&endpoint.api_key)?)
            .json(&payload)
            .send()
            .await?;

        let status = response.status();
        if !status.is_success() {
            let error_text = response.text().await.unwrap_or_else(|e| format!("(could not read error body: {e})"));
            bail!("API stream request failed with status {}: {}", status, error_text.trim().chars().take(500).collect::<String>());
        }

        // Parse SSE stream
        let chunks = Vec::new();
        let mut content_buffer = String::new();
        let mut reasoning_buffer = String::new();
        let mut tool_call_chunks: Vec<Value> = Vec::new();
        let mut _total_usage: Option<TokenUsage> = None;
        let mut finish_reason: Option<String> = None;

        let mut stream = response.bytes_stream();
        let mut sse_buffer = String::new();

        let mut process_chunk = |chunk: StreamChunk| {
            if !chunk.content.is_empty() {
                content_buffer.push_str(&chunk.content);
            }
            if !chunk.reasoning_content.is_empty() {
                reasoning_buffer.push_str(&chunk.reasoning_content);
            }
            if let Some(tc) = chunk.tool_call {
                tool_call_chunks.push(tc);
            }
            if let Some(tcs) = chunk.tool_calls {
                tool_call_chunks.extend(tcs);
            }
            if let Some(usage) = chunk.usage {
                _total_usage = Some(usage);
            }
            if let Some(reason) = chunk.finish_reason {
                finish_reason = Some(reason);
            }
        };

        while let Some(item) = stream.next().await {
            let bytes = item?;
            let text = String::from_utf8_lossy(&bytes);
            sse_buffer.push_str(&text);

            // Process complete lines in the buffer
            while let Some(newline_pos) = sse_buffer.find('\n') {
                let line = sse_buffer[..newline_pos].to_string();
                sse_buffer = sse_buffer[newline_pos + 1..].to_string();

                if let Ok(Some(chunk)) = parse_stream_line(&line) {
                    process_chunk(chunk);
                }
            }
        }

        // Process any remaining data in the buffer
        if !sse_buffer.trim().is_empty() {
            if let Ok(Some(chunk)) = parse_stream_line(&sse_buffer) {
                process_chunk(chunk);
            }
        }

        // Aggregate tool calls into final ToolCall structs
        let tool_calls = aggregate_stream_tool_calls(&tool_call_chunks);
        let raw_tool_calls: Vec<Value> = tool_calls.iter().map(|tc| {
            json!({
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.name,
                    "arguments": tc.arguments
                }
            })
        }).collect();

        let model_response = ModelResponse {
            content: content_buffer,
            tool_calls,
            raw_tool_calls,
            finish_reason,
        };

        Ok((chunks, model_response))
    }

    /// Stream chat completions, sending each `StreamChunk` through `tx` in real-time.
    /// Returns a `JoinHandle` that completes with the final `ModelResponse` when the
    /// stream ends. Callers can receive chunks via the `mpsc::Receiver` while the
    /// stream is still active.
    pub fn stream_chat_to_channel(
        self: &Arc<Self>,
        messages: Vec<ChatMessage>,
        tools: Option<Vec<Value>>,
        model: Option<String>,
        tx: mpsc::Sender<StreamChunk>,
    ) -> JoinHandle<Result<ModelResponse>> {
        let client = Arc::clone(self);
        tokio::spawn(async move {
            let (endpoint, raw_model, _) = client.resolve_endpoint_and_model(model.as_deref())?;
            let base_url = Self::normalize_base_url(&endpoint.base_url);
            let (url, payload) = match endpoint.protocol {
                ModelProtocol::Chat => (
                    format!("{base_url}/v1/chat/completions"),
                    client.chat_payload(&endpoint, &raw_model, &messages, tools.as_deref(), true),
                ),
                ModelProtocol::Responses => (
                    format!("{base_url}/v1/responses"),
                    client.responses_payload(&endpoint, &raw_model, &messages, tools.as_deref(), true),
                ),
            };

            let response = client
                .client
                .post(url)
                .headers(client.auth_headers(&endpoint.api_key)?)
                .json(&payload)
                .send()
                .await?;

            let status = response.status();
            if !status.is_success() {
                let error_text = response.text().await.unwrap_or_else(|e| format!("(could not read error body: {e})"));
                bail!("API stream request failed with status {}: {}", status, error_text.trim().chars().take(500).collect::<String>());
            }

            // Parse SSE stream and forward chunks through the channel
            let mut content_buffer = String::new();
            let mut reasoning_buffer = String::new();
            let mut tool_call_chunks: Vec<Value> = Vec::new();
            let mut _total_usage: Option<TokenUsage> = None;
            let mut finish_reason: Option<String> = None;

            let mut stream = response.bytes_stream();
            let mut sse_buffer = String::new();

            while let Some(item) = stream.next().await {
                let bytes = item?;
                let text = String::from_utf8_lossy(&bytes);
                sse_buffer.push_str(&text);

                // Process complete lines in the buffer
                while let Some(newline_pos) = sse_buffer.find('\n') {
                    let line = sse_buffer[..newline_pos].to_string();
                    sse_buffer = sse_buffer[newline_pos + 1..].to_string();

                    if let Ok(Some(chunk)) = parse_stream_line(&line) {
                        // Accumulate for final response
                        if !chunk.content.is_empty() {
                            content_buffer.push_str(&chunk.content);
                        }
                        if !chunk.reasoning_content.is_empty() {
                            reasoning_buffer.push_str(&chunk.reasoning_content);
                        }
                        if let Some(tc) = chunk.tool_call.clone() {
                            tool_call_chunks.push(tc);
                        }
                        if let Some(tcs) = chunk.tool_calls.clone() {
                            tool_call_chunks.extend(tcs);
                        }
                        if let Some(usage) = chunk.usage.clone() {
                            _total_usage = Some(usage);
                        }
                        if let Some(reason) = chunk.finish_reason.clone() {
                            finish_reason = Some(reason);
                        }
                        // Forward chunk through channel (non-fatal if receiver dropped)
                        let _ = tx.send(chunk).await;
                    }
                }
            }

            // Process any remaining data in the buffer
            if !sse_buffer.trim().is_empty() {
                if let Ok(Some(chunk)) = parse_stream_line(&sse_buffer) {
                    if !chunk.content.is_empty() {
                        content_buffer.push_str(&chunk.content);
                    }
                    if let Some(reason) = chunk.finish_reason.clone() {
                        finish_reason = Some(reason);
                    }
                    let _ = tx.send(chunk).await;
                }
            }

            // Aggregate tool calls into final ToolCall structs
            let tool_calls = aggregate_stream_tool_calls(&tool_call_chunks);
            let raw_tool_calls: Vec<Value> = tool_calls.iter().map(|tc| {
                json!({
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": tc.arguments
                    }
                })
            }).collect();

            Ok(ModelResponse {
                content: content_buffer,
                tool_calls,
                raw_tool_calls,
                finish_reason,
            })
        })
    }

    pub async fn complete(
        &self,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
        model: Option<&str>,
    ) -> Result<ModelResponse> {
        let (endpoint, raw_model, _) = self.resolve_endpoint_and_model(model)?;
        let base_url = Self::normalize_base_url(&endpoint.base_url);
        let (url, payload) = match endpoint.protocol {
            ModelProtocol::Chat => (
                format!("{base_url}/v1/chat/completions"),
                self.chat_payload(&endpoint, &raw_model, messages, tools, false),
            ),
            ModelProtocol::Responses => (
                format!("{base_url}/v1/responses"),
                self.responses_payload(&endpoint, &raw_model, messages, tools, false),
            ),
        };

        let response = self
            .client
            .post(url)
            .headers(self.auth_headers(&endpoint.api_key)?)
            .json(&payload)
            .send()
            .await?;

        let status = response.status();
        if !status.is_success() {
            // Try to read the error body as text for better error messages
            let error_text = response.text().await.unwrap_or_else(|e| format!("(could not read error body: {e})"));
            bail!("API request failed with status {}: {}", status, error_text.trim().chars().take(500).collect::<String>());
        }

        // Try to parse as JSON, with a text fallback for non-JSON responses
        let body: Value = match response.json().await {
            Ok(v) => v,
            Err(e) => {
                // The response might not be JSON (e.g., HTML error page, plain text)
                // Try to get the text for a meaningful error
                bail!("error decoding response body: {}. The API endpoint may be incorrect or returned a non-JSON response.", e);
            }
        };

        match endpoint.protocol {
            ModelProtocol::Chat => parse_chat_completion_response(&body),
            ModelProtocol::Responses => parse_responses_response(&body),
        }
    }

    pub fn parse_chat_completion_response(body: &Value) -> Result<ModelResponse> {
        parse_chat_completion_response(body)
    }

    pub fn parse_responses_response(body: &Value) -> Result<ModelResponse> {
        parse_responses_response(body)
    }

    fn apply_active_endpoint(&mut self) {
        if let Some(endpoint) = self.active_endpoint().cloned() {
            self.base_url = Self::normalize_base_url(&endpoint.base_url);
            self.api_key = endpoint.api_key;
        }
    }

    async fn list_models_for_endpoint(
        &self,
        endpoint: &ModelEndpointSettings,
        prefix: bool,
    ) -> Result<Vec<ModelInfo>> {
        let base_url = Self::normalize_base_url(&endpoint.base_url);
        let response = self
            .client
            .get(format!("{base_url}/v1/models"))
            .headers(self.auth_headers(&endpoint.api_key)?)
            .send()
            .await?;

        let status = response.status();
        if !status.is_success() {
            let error_text = response.text().await.unwrap_or_else(|e| format!("(could not read error body: {e})"));
            bail!("Models list request failed with status {}: {}", status, error_text.trim().chars().take(500).collect::<String>());
        }

        let body: Value = response.json().await.unwrap_or(Value::Null);
        let models = body
            .get("data")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(|item| {
                let id = item.get("id")?.as_str()?;
                let model_id = if prefix {
                    format!("{}/{}", endpoint.id, id)
                } else {
                    id.to_string()
                };
                Some(ModelInfo {
                    id: model_id,
                    owned_by: item
                        .get("owned_by")
                        .and_then(Value::as_str)
                        .unwrap_or("unknown")
                        .to_string(),
                    endpoint_id: endpoint.id.clone(),
                    endpoint_name: endpoint.name.clone(),
                    raw_id: id.to_string(),
                    protocol: match endpoint.protocol {
                        ModelProtocol::Chat => "chat".to_string(),
                        ModelProtocol::Responses => "responses".to_string(),
                    },
                })
            })
            .collect();
        Ok(models)
    }

    fn request_params_for(&self, endpoint: &ModelEndpointSettings) -> Map<String, Value> {
        let mut params = self.request_params.clone();
        params.extend(endpoint.request_params.clone());
        params
    }

    fn auth_headers(&self, api_key: &str) -> Result<HeaderMap> {
        let mut headers = HeaderMap::new();
        headers.insert(
            AUTHORIZATION,
            HeaderValue::from_str(&format!("Bearer {api_key}"))?,
        );
        headers.insert(
            USER_AGENT,
            HeaderValue::from_str(&format!("codeflow-rst/{}", crate::VERSION))?,
        );
        Ok(headers)
    }
}

fn parse_chat_completion_response(body: &Value) -> Result<ModelResponse> {
    let choice = body
        .get("choices")
        .and_then(Value::as_array)
        .and_then(|choices| choices.first())
        .context("Chat completion response missing choices[0]")?;
    let message = choice
        .get("message")
        .context("Chat completion response missing message")?;
    let content = match message.get("content") {
        Some(Value::String(content)) => content.clone(),
        Some(Value::Array(parts)) => parts
            .iter()
            .filter_map(|part| part.get("text").and_then(Value::as_str))
            .collect::<Vec<_>>()
            .join(""),
        _ => String::new(),
    };
    let raw_tool_calls = message
        .get("tool_calls")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let tool_calls = raw_tool_calls
        .iter()
        .filter_map(tool_call_from_chat_value)
        .collect();
    Ok(ModelResponse {
        content,
        tool_calls,
        raw_tool_calls,
        finish_reason: choice
            .get("finish_reason")
            .and_then(Value::as_str)
            .map(ToString::to_string),
    })
}

fn parse_responses_response(body: &Value) -> Result<ModelResponse> {
    let mut content_parts = Vec::new();
    let mut tool_calls = Vec::new();
    let mut raw_tool_calls = Vec::new();
    for item in body
        .get("output")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
    {
        match item.get("type").and_then(Value::as_str) {
            Some("message") => {
                for part in item
                    .get("content")
                    .and_then(Value::as_array)
                    .into_iter()
                    .flatten()
                {
                    if let Some(text) = part
                        .get("text")
                        .or_else(|| part.get("output_text"))
                        .and_then(Value::as_str)
                    {
                        content_parts.push(text.to_string());
                    }
                }
            }
            Some("function_call") => {
                raw_tool_calls.push(item.clone());
                tool_calls.push(ToolCall {
                    id: item
                        .get("call_id")
                        .or_else(|| item.get("id"))
                        .and_then(Value::as_str)
                        .unwrap_or_default()
                        .to_string(),
                    name: item
                        .get("name")
                        .and_then(Value::as_str)
                        .unwrap_or_default()
                        .to_string(),
                    arguments: item
                        .get("arguments")
                        .and_then(Value::as_str)
                        .unwrap_or("{}")
                        .to_string(),
                });
            }
            _ => {}
        }
    }
    Ok(ModelResponse {
        content: content_parts.join(""),
        tool_calls,
        raw_tool_calls,
        finish_reason: body
            .get("status")
            .and_then(Value::as_str)
            .map(ToString::to_string),
    })
}

fn tool_call_from_chat_value(value: &Value) -> Option<ToolCall> {
    let function = value.get("function")?;
    Some(ToolCall {
        id: value.get("id").and_then(Value::as_str)?.to_string(),
        name: function.get("name").and_then(Value::as_str)?.to_string(),
        arguments: function
            .get("arguments")
            .and_then(Value::as_str)
            .unwrap_or("{}")
            .to_string(),
    })
}

fn messages_to_responses_input(messages: &[ChatMessage]) -> Vec<Value> {
    let mut items = Vec::new();
    for message in messages {
        if message.role == "tool" {
            items.push(json!({
                "type": "function_call_output",
                "call_id": message.tool_call_id.clone().unwrap_or_default(),
                "output": message.content.as_str().unwrap_or_default(),
            }));
            continue;
        }

        if !message.content.is_null() {
            items.push(json!({
                "role": message.role,
                "content": message.content,
            }));
        }
        if let Some(tool_calls) = &message.tool_calls {
            for tool_call in tool_calls {
                let function = tool_call.get("function").cloned().unwrap_or_else(|| json!({}));
                items.push(json!({
                    "type": "function_call",
                    "call_id": tool_call.get("id").and_then(Value::as_str).unwrap_or_default(),
                    "name": function.get("name").and_then(Value::as_str).unwrap_or_default(),
                    "arguments": function.get("arguments").and_then(Value::as_str).unwrap_or_default(),
                }));
            }
        }
    }
    items
}

fn tools_to_responses_tools(tools: &[Value]) -> Vec<Value> {
    tools
        .iter()
        .map(|tool| {
            if tool.get("type").and_then(Value::as_str) != Some("function") {
                return tool.clone();
            }
            let function = tool.get("function").cloned().unwrap_or_else(|| json!({}));
            json!({
                "type": "function",
                "name": function.get("name").and_then(Value::as_str).unwrap_or_default(),
                "description": function.get("description").and_then(Value::as_str).unwrap_or_default(),
                "parameters": function.get("parameters").cloned().unwrap_or_else(|| json!({})),
            })
        })
        .collect()
}
