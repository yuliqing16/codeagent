//! Agent core module — main orchestration logic.

pub mod collaboration;
pub mod context;
pub mod history;
pub mod prompt_builder;
pub mod subagent;
pub mod tool_execution;

use anyhow::Result;
use async_trait::async_trait;
use serde_json::Value;

use crate::agent::collaboration::{CollaborationMode, get_mode_allowed_tools, get_mode_system_prompts};
use crate::agent::context::ContextManager;
use crate::agent::tool_execution::{ToolCall, run_tool_batch};
use crate::model::{ChatMessage, ModelResponse, OpenAiClient, StreamChunk};
use crate::project_context::ProjectContext;
use crate::tools::ToolRegistry;
use crate::tools::plan_mode;

#[async_trait]
pub trait ModelResponder: Send + Sync {
    async fn complete_messages(
        &self,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
    ) -> Result<ModelResponse>;

    async fn stream_messages(
        &self,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
    ) -> Result<Vec<StreamChunk>>;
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

    async fn stream_messages(
        &self,
        messages: &[ChatMessage],
        tools: Option<&[Value]>,
    ) -> Result<Vec<StreamChunk>> {
        // Use real SSE streaming with parse_stream_line
        let (chunks, _response) = self.stream_chat_chunks(messages, tools, None).await?;
        if chunks.is_empty() {
            // Fallback to non-streaming if stream was empty
            let response = self.complete(messages, tools, None).await?;
            let chunk = StreamChunk {
                content: response.content,
                reasoning_content: String::new(),
                tool_call: None,
                tool_calls: None,
                finish_reason: response.finish_reason,
                usage: None,
            };
            Ok(vec![chunk])
        } else {
            Ok(chunks)
        }
    }
}

/// How many tool-call turns without a TodoWrite before nudging.
const TODO_NUDGE_THRESHOLD: usize = 3;

pub struct Agent {
    pub context: ContextManager,
    pub tools: ToolRegistry,
    pub collaboration_mode: CollaborationMode,
    pub default_timeout_ms: Option<u64>,
    pub auto_compress: bool,

    /// Legacy messages kept for backward compatibility (used when context is not active).
    messages: Vec<ChatMessage>,
    project_context: ProjectContext,

    // Internal state
    cancelled: bool,
    tool_turns_since_todo: usize,
}

impl Default for Agent {
    fn default() -> Self {
        Self {
            context: ContextManager::default(),
            tools: ToolRegistry::new(),
            collaboration_mode: CollaborationMode::Build,
            default_timeout_ms: None,
            auto_compress: true,
            messages: Vec::new(),
            project_context: ProjectContext::default(),
            cancelled: false,
            tool_turns_since_todo: 0,
        }
    }
}

impl Agent {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn with_tools(tools: ToolRegistry, default_timeout_ms: Option<u64>) -> Self {
        Self {
            tools,
            default_timeout_ms,
            ..Self::default()
        }
    }

    pub fn with_context(context: ContextManager, tools: ToolRegistry) -> Self {
        Self {
            context,
            tools,
            ..Self::default()
        }
    }

    // ------------------------------------------------------------------
    // Message management (legacy, for backward compatibility)
    // ------------------------------------------------------------------

    pub fn push_user_message(&mut self, content: impl Into<String>) {
        let content = content.into();
        self.context.add_message(crate::agent::context::Message::user(&content));
        // Also keep legacy messages for backward compat
        self.messages.push(ChatMessage::text("user", &content));
    }

    pub fn messages(&self) -> &[ChatMessage] {
        &self.messages
    }

    /// Push a pre-built ChatMessage to the legacy message list.
    /// This is used by the TUI background task to record assistant/tool messages.
    pub fn push_legacy_message(&mut self, msg: ChatMessage) {
        self.messages.push(msg);
    }

    pub fn project_context(&self) -> &ProjectContext {
        &self.project_context
    }

    pub fn set_project_context(&mut self, project_context: ProjectContext) {
        // Load project docs into context manager
        for doc in &project_context.project_docs {
            self.context.add_project_doc(&doc.name, &doc.content);
        }
        if let Some(system_prompt) = &project_context.system_prompt {
            if !system_prompt.trim().is_empty() {
                self.context.set_system_prompt(system_prompt);
            }
        }
        self.project_context = project_context;
    }

    pub fn model_messages(&self) -> Vec<ChatMessage> {
        // Use ContextManager's build_messages for proper layering
        let extra = get_mode_system_prompts(self.collaboration_mode);
        self.context.build_messages(&extra)
    }

    pub fn restore_messages(&mut self, messages: Vec<ChatMessage>) {
        // Clear context messages and re-add from legacy format
        self.messages = messages;
        // Note: ContextManager messages are independent; we sync on demand
    }

    pub fn clear_messages(&mut self) {
        self.messages.clear();
        self.context.clear();
    }

    // ------------------------------------------------------------------
    // Cancellation
    // ------------------------------------------------------------------

    pub fn cancel(&mut self) {
        self.cancelled = true;
    }

    pub fn reset_cancel(&mut self) {
        self.cancelled = false;
    }

    // ------------------------------------------------------------------
    // Collaboration mode
    // ------------------------------------------------------------------

    pub fn set_collaboration_mode(&mut self, mode: CollaborationMode) {
        self.collaboration_mode = mode;
    }

    // ------------------------------------------------------------------
    // Tool specs
    // ------------------------------------------------------------------

    fn get_allowed_tools(&self) -> Option<Vec<String>> {
        let registered = self.tools.list_names();
        get_mode_allowed_tools(self.collaboration_mode, &registered)
    }

    // ------------------------------------------------------------------
    // Plan state injection
    // ------------------------------------------------------------------

    fn inject_plan_state(&mut self) {
        let plan_text = {
            let todo_tool = self.tools.get("TodoWrite");
            if let Some(_tool) = todo_tool {
                // Try to get todos via downcasting
                let tool_arc = self.tools.get_arc("TodoWrite");
                if let Some(todo_arc) = tool_arc {
                    // We need to execute a get_todos call - use the TodoWriteTool directly
                    // For now, we'll check the TodoWriteTool's state
                    if let Some(todo_tool) = todo_arc.as_ref().as_any().downcast_ref::<crate::tools::TodoWriteTool>() {
                        let todos = todo_tool.get_todos();
                        if todos.is_empty() {
                            String::new()
                        } else {
                            let mut lines = vec!["# Active plan (update with TodoWrite after completing each item)".to_string()];
                            for item in &todos {
                                let icon = if item.status == "completed" { "✔" } else if item.status == "in_progress" { "►" } else { "□" };
                                lines.push(format!("  {icon} {}", item.content));
                            }
                            lines.join("\n")
                        }
                    } else {
                        String::new()
                    }
                } else {
                    String::new()
                }
            } else {
                String::new()
            }
        };
        self.context.set_plan_text(&plan_text);
    }

    fn should_nudge_todo(&self) -> bool {
        if self.tool_turns_since_todo < TODO_NUDGE_THRESHOLD {
            return false;
        }
        let tool_arc = self.tools.get_arc("TodoWrite");
        if let Some(todo_arc) = tool_arc {
            if let Some(todo_tool) = todo_arc.as_ref().as_any().downcast_ref::<crate::tools::TodoWriteTool>() {
                let todos = todo_tool.get_todos();
                if todos.is_empty() {
                    return false;
                }
                return todos.iter().any(|t| t.status != "completed");
            }
        }
        false
    }

    // ------------------------------------------------------------------
    // Auto-compression
    // ------------------------------------------------------------------

    /// Automatically compress context using LLM summarization.
    /// Returns Ok(true) if compression was performed.
    pub async fn auto_compress_context(
        &mut self,
        model_client: &impl ModelResponder,
    ) -> Result<bool> {
        if !self.context.should_compress() {
            return Ok(false);
        }

        // First try micro_compact
        self.context.micro_compact(false);

        // Then try prune
        self.context.prune_tool_outputs(false);

        // If still over threshold, do LLM compression
        if !self.context.should_compress() {
            return Ok(false);
        }

        // Build compression messages
        let compression_msgs = self.context.build_compression_messages();

        // Call LLM to generate summary (with retries)
        let mut _last_err: Option<anyhow::Error> = None;
        for attempt in 0..3u32 {
            match model_client.complete_messages(&compression_msgs, None).await {
                Ok(response) => {
                    let summary = response.content;
                    // ~10% of max_tokens in chars (tokens * 4 chars / 10)
                    let max_summary_len = (self.context.max_tokens as usize / 10) * 3;
                    let summary = if summary.len() > max_summary_len {
                        summary[..max_summary_len].to_string()
                    } else {
                        summary
                    };
                    self.context.compress(&summary);
                    self.context.add_continue_prompt();
                    self.context.micro_compact_last_msg_count = 0;
                    self.context.prune_last_msg_count = 0;
                    return Ok(true);
                }
                Err(e) => {
                    _last_err = Some(e);
                    if attempt < 2 {
                        tokio::time::sleep(std::time::Duration::from_secs(
                            2_u64.pow(attempt),
                        ))
                        .await;
                    }
                }
            }
        }

        // If all retries failed, fall back to simple truncation
        self.context
            .compress("Context compressed due to length limits.");
        self.context.add_continue_prompt();
        Ok(true)
    }

    // ------------------------------------------------------------------
    // Core processing
    // ------------------------------------------------------------------

    pub async fn process_response(&mut self, response: ModelResponse) -> Result<AgentTurnResult> {
        self.messages.push(ChatMessage::assistant_with_tool_calls(
            response.content.clone(),
            response.raw_tool_calls.clone(),
        ));

        // Also add to context manager
        if !response.tool_calls.is_empty() {
            let tool_calls: Vec<crate::agent::context::ToolCall> = response
                .raw_tool_calls
                .iter()
                .filter_map(|tc| {
                    let function = tc.get("function")?;
                    Some(crate::agent::context::ToolCall {
                        id: tc.get("id").and_then(Value::as_str)?.to_string(),
                        r#type: "function".to_string(),
                        name: function.get("name").and_then(Value::as_str)?.to_string(),
                        arguments: function.get("arguments").and_then(Value::as_str).unwrap_or("{}").to_string(),
                    })
                })
                .collect();
            self.context.add_message(
                crate::agent::context::Message {
                    role: "assistant".to_string(),
                    content: if response.content.is_empty() { None } else { Some(response.content.clone()) },
                    tool_calls: if tool_calls.is_empty() { None } else { Some(tool_calls) },
                    tool_call_id: None,
                    reasoning_content: None,
                },
            );
        } else if !response.content.is_empty() {
            self.context.add_message(crate::agent::context::Message::assistant(&response.content));
        }

        if response.tool_calls.is_empty() {
            return Ok(AgentTurnResult {
                content: response.content,
                tool_results: Vec::new(),
            });
        }

        let allowed = self.get_allowed_tools();
        let tool_results =
            run_tool_batch(&response.tool_calls, &self.tools, allowed.as_deref(), self.default_timeout_ms).await;

        for (tool_call, result) in response.tool_calls.iter().zip(&tool_results) {
            self.messages
                .push(ChatMessage::tool_result(tool_call.id.clone(), result.clone()));
            self.context.add_message(
                crate::agent::context::Message::tool_result(&tool_call.id, result),
            );

            // Record facts
            self.record_tool_fact(tool_call, result);
        }

        // Track TodoWrite usage
        let todo_called = response.tool_calls.iter().any(|tc| tc.name == "TodoWrite");
        if todo_called {
            self.tool_turns_since_todo = 0;
        } else {
            self.tool_turns_since_todo += 1;
        }

        Ok(AgentTurnResult {
            content: response.content,
            tool_results,
        })
    }

    fn record_tool_fact(&mut self, tool_call: &ToolCall, result: &str) {
        let name = &tool_call.name;
        if ["Write", "Edit", "MultiEdit", "PatchApply", "RevertOwnChanges"].contains(&name.as_str()) {
            let args = crate::agent::tool_execution::parse_tool_arguments(name, Some(&tool_call.arguments));
            if let Ok(args) = args {
                let key = args.get("file_path")
                    .or_else(|| args.get("patch"))
                    .and_then(Value::as_str)
                    .unwrap_or(name);
                let status = if result.to_ascii_lowercase().starts_with("error") { "error" } else { "changed" };
                self.context.record_fact("file", key, &format!("{name} {status}"));
            }
        }
        if name == "Verify" {
            let args = crate::agent::tool_execution::parse_tool_arguments(name, Some(&tool_call.arguments));
            if let Ok(args) = args {
                let first_line = result.lines().next().unwrap_or("Verification: unknown");
                let command = args.get("command").and_then(Value::as_str).unwrap_or("auto");
                let status = first_line.trim_start_matches("Verification: ");
                self.context.record_fact("verification", command, status);
            }
        }
    }

    pub async fn process_once(
        &mut self,
        model_client: &impl ModelResponder,
        user_input: &str,
    ) -> Result<AgentTurnResult> {
        // Sync collaboration mode from shared state (set by EnterPlanMode/ExitPlanMode tools)
        self.collaboration_mode = plan_mode::get_shared_mode();

        self.push_user_message(user_input);
        self.inject_plan_state();

        // Auto-compress if needed
        if self.auto_compress {
            self.auto_compress_context(model_client).await.ok();
        }

        let allowed = self.get_allowed_tools();
        let tool_specs = self.tools.specs_filtered(allowed.as_deref());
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
        // Sync collaboration mode from shared state
        self.collaboration_mode = plan_mode::get_shared_mode();

        self.push_user_message(user_input);
        self.reset_cancel();

        let mut combined = AgentTurnResult {
            content: String::new(),
            tool_results: Vec::new(),
        };

        for _ in 0..max_turns.max(1) {
            // Sync collaboration mode each iteration (tools may have changed it)
            self.collaboration_mode = plan_mode::get_shared_mode();

            // Auto-compress if needed
            if self.auto_compress {
                self.auto_compress_context(model_client).await.ok();
            }

            if self.cancelled {
                combined.content.push_str("\n[Operation cancelled]");
                return Ok(combined);
            }

            self.inject_plan_state();

            let allowed = self.get_allowed_tools();
            let tool_specs = self.tools.specs_filtered(allowed.as_deref());
            let model_messages = self.model_messages();
            let response = model_client
                .complete_messages(
                    &model_messages,
                    (!tool_specs.is_empty()).then_some(tool_specs.as_slice()),
                )
                .await?;

            let had_tools = !response.tool_calls.is_empty();
            let turn = self.process_response(response).await?;

            if !turn.content.is_empty() {
                if !combined.content.is_empty() {
                    combined.content.push('\n');
                }
                combined.content.push_str(&turn.content);
            }
            combined.tool_results.extend(turn.tool_results);

            // Nudge todo if needed
            if self.should_nudge_todo() {
                let nudge = "\n<system-reminder>You have an active plan but haven't updated TodoWrite recently. Mark completed items and advance in_progress before continuing.</system-reminder>";
                // Append to the last message in context
                if let Some(last_msg) = self.context.messages.last_mut() {
                    if let Some(content) = &mut last_msg.content {
                        content.push_str(nudge);
                    }
                }
            }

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
