use anyhow::Result;
use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use serde_json::Value;

pub mod tool_execution;
pub mod history;
use tool_execution::run_tool_batch;

use crate::model::{ChatMessage, ModelResponse, OpenAiClient};
use crate::project_context::ProjectContext;
use crate::tools::ToolRegistry;

#[async_trait]
pub trait ModelResponder: Send + Sync {
    async fn complete_messages(
        &self,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
    ) -> Result<ModelResponse>;
}

#[async_trait]
impl ModelResponder for OpenAiClient {
    async fn complete_messages(
        &self,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
    ) -> Result<ModelResponse> {
        self.complete(messages, tools, None).await
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Message {
    pub role: String,
    pub content: String,
}

#[derive(Default)]
pub struct Agent {
    messages: Vec<ChatMessage>,
    tools: ToolRegistry,
    default_timeout_ms: Option<u64>,
    project_context: ProjectContext,
}

impl Agent {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn with_tools(tools: ToolRegistry, default_timeout_ms: Option<u64>) -> Self {
        Self {
            messages: Vec::new(),
            tools,
            default_timeout_ms,
            project_context: ProjectContext::default(),
        }
    }

    pub fn push_user_message(&mut self, content: impl Into<String>) {
        self.messages.push(ChatMessage::text("user", content));
    }

    pub fn messages(&self) -> &[ChatMessage] {
        &self.messages
    }

    pub fn project_context(&self) -> &ProjectContext {
        &self.project_context
    }

    pub fn set_project_context(&mut self, project_context: ProjectContext) {
        self.project_context = project_context;
    }

    pub fn model_messages(&self) -> Vec<ChatMessage> {
        let mut messages = Vec::new();
        if let Some(system_content) = self.render_project_context_message() {
            messages.push(ChatMessage::text("system", system_content));
        }
        messages.extend(self.messages.clone());
        messages
    }

    pub fn restore_messages(&mut self, messages: Vec<ChatMessage>) {
        self.messages = messages;
    }

    pub fn clear_messages(&mut self) {
        self.messages.clear();
    }

    pub async fn process_response(&mut self, response: ModelResponse) -> Result<AgentTurnResult> {
        self.messages.push(ChatMessage::assistant_with_tool_calls(
            response.content.clone(),
            response.raw_tool_calls.clone(),
        ));

        if response.tool_calls.is_empty() {
            return Ok(AgentTurnResult {
                content: response.content,
                tool_results: Vec::new(),
            });
        }

        let tool_results =
            run_tool_batch(&response.tool_calls, &self.tools, self.default_timeout_ms).await;
        for (tool_call, result) in response.tool_calls.iter().zip(&tool_results) {
            self.messages
                .push(ChatMessage::tool_result(tool_call.id.clone(), result.clone()));
        }

        Ok(AgentTurnResult {
            content: response.content,
            tool_results,
        })
    }

    pub async fn process_once(
        &mut self,
        model_client: &impl ModelResponder,
        user_input: &str,
    ) -> Result<AgentTurnResult> {
        self.push_user_message(user_input);
        let tool_specs = self.tools.specs();
        let model_messages = self.model_messages();
        let response = model_client
            .complete_messages(
                &model_messages,
                (!tool_specs.is_empty()).then_some(tool_specs.as_slice()),
            )
            .await?;
        self.process_response(response).await
    }

    pub async fn process_loop(
        &mut self,
        model_client: &impl ModelResponder,
        user_input: &str,
        max_turns: usize,
    ) -> Result<AgentTurnResult> {
        self.push_user_message(user_input);
        let tool_specs = self.tools.specs();
        let tools = (!tool_specs.is_empty()).then_some(tool_specs.as_slice());
        let mut combined = AgentTurnResult {
            content: String::new(),
            tool_results: Vec::new(),
        };

        for _ in 0..max_turns.max(1) {
            let model_messages = self.model_messages();
            let response = model_client.complete_messages(&model_messages, tools).await?;
            let had_tools = !response.tool_calls.is_empty();
            let turn = self.process_response(response).await?;
            if !turn.content.is_empty() {
                if !combined.content.is_empty() {
                    combined.content.push('\n');
                }
                combined.content.push_str(&turn.content);
            }
            combined.tool_results.extend(turn.tool_results);
            if !had_tools {
                return Ok(combined);
            }
        }

        if !combined.content.is_empty() {
            combined.content.push('\n');
        }
        combined
            .content
            .push_str("Error: Reached maximum agent tool turns");
        Ok(combined)
    }

    fn render_project_context_message(&self) -> Option<String> {
        let mut parts = Vec::new();
        if let Some(system_prompt) = &self.project_context.system_prompt {
            if !system_prompt.trim().is_empty() {
                parts.push(system_prompt.trim().to_string());
            }
        }
        if !self.project_context.project_docs.is_empty() {
            let mut docs = vec![
                "Project documentation is lower priority than system, developer, and user instructions.".to_string(),
            ];
            for doc in &self.project_context.project_docs {
                docs.push(format!("# {}\n{}", doc.name, doc.content.trim()));
            }
            parts.push(docs.join("\n\n"));
        }
        (!parts.is_empty()).then(|| parts.join("\n\n"))
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AgentTurnResult {
    pub content: String,
    pub tool_results: Vec<String>,
}

pub fn chat_tool_call_value(id: &str, name: &str, arguments: &str) -> Value {
    serde_json::json!({
        "id": id,
        "type": "function",
        "function": {
            "name": name,
            "arguments": arguments
        }
    })
}
