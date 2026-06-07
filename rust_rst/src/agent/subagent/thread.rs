//! SubAgentThread — isolated tokio task wrapping a model->tool loop.

use std::collections::HashMap;
use std::sync::Arc;

use crate::agent::context::ContextManager;
use crate::agent::tool_execution::{ToolCall, parse_tool_arguments, run_tool_batch};
use crate::tools::ToolRegistry;

use super::types::{AgentRoleConfig, AgentStatus, SubAgentEvent, SubAgentResult};

type EventCallback = Arc<dyn Fn(SubAgentEvent) + Send + Sync>;

/// An isolated agent thread that runs a model->tool loop.
pub struct SubAgentThread {
    pub task_id: String,
    pub config: AgentRoleConfig,
    pub context: ContextManager,
    pub tool_registry: ToolRegistry,
    pub status: AgentStatus,

    model_client: Arc<dyn crate::agent::ModelResponder + Send + Sync>,
    on_event: Option<EventCallback>,
    cancelled: bool,
    tool_calls_count: usize,
    turns_used: usize,
    files_read: Vec<String>,
    files_changed: Vec<String>,
}

impl SubAgentThread {
    pub fn new(
        task_id: String,
        model_client: Arc<dyn crate::agent::ModelResponder + Send + Sync>,
        tool_registry: ToolRegistry,
        config: AgentRoleConfig,
        context: ContextManager,
        on_event: Option<EventCallback>,
    ) -> Self {
        Self {
            task_id,
            model_client,
            tool_registry,
            config,
            context,
            on_event,
            status: AgentStatus::Initializing,
            cancelled: false,
            tool_calls_count: 0,
            turns_used: 0,
            files_read: Vec::new(),
            files_changed: Vec::new(),
        }
    }

    /// Cancel the thread.
    pub fn cancel(&mut self) {
        self.cancelled = true;
    }

    /// Add a message from the parent agent.
    pub fn add_parent_message(&mut self, content: &str) {
        let content = content.trim();
        if !content.is_empty() {
            self.context.add_message(crate::agent::context::Message::user(
                format!("Message from parent:\n{content}"),
            ));
        }
    }

    /// Run the agent loop to completion.
    pub async fn run(&mut self, input_text: &str) -> SubAgentResult {
        self.status = AgentStatus::Running;
        self.emit_event("started", HashMap::new());

        match tokio::time::timeout(
            std::time::Duration::from_secs_f64(self.config.timeout),
            self.run_internal(input_text),
        )
        .await
        {
            Ok(result) => result,
            Err(_) => {
                self.status = AgentStatus::TimedOut;
                self.emit_event("timeout", HashMap::new());
                self.make_result(false, Some("Timeout"))
            }
        }
    }

    async fn run_internal(&mut self, input_text: &str) -> SubAgentResult {
        self.context.add_message(crate::agent::context::Message::user(input_text));

        for turn in 0..self.config.max_turns {
            if self.cancelled {
                self.status = AgentStatus::Cancelled;
                self.emit_event("cancelled", HashMap::new());
                return self.make_result(false, Some("Cancelled"));
            }

            self.turns_used = (turn + 1) as usize;
            let mut data = HashMap::new();
            data.insert("turn".to_string(), (turn + 1).to_string());
            self.emit_event("turn", data);

            // Auto-compress if needed
            if self.context.should_compress() {
                self.context.micro_compact(false);
                self.context.prune_tool_outputs(false);
            }

            let messages = self.context.build_messages(&[]);
            let tools = self.get_tools();
            let tool_slice: Option<&[serde_json::Value]> = if tools.is_empty() {
                None
            } else {
                Some(&tools)
            };

            let response = match self.model_client.complete_messages(&messages, tool_slice).await {
                Ok(r) => r,
                Err(e) => {
                    self.status = AgentStatus::Errored;
                    return self.make_result(false, Some(&e.to_string()));
                }
            };

            let _had_tools = !response.tool_calls.is_empty();

            // Add assistant message to context
            if !response.tool_calls.is_empty() {
                let tool_calls: Vec<crate::agent::context::ToolCall> = response
                    .raw_tool_calls
                    .iter()
                    .filter_map(|tc| {
                        let function = tc.get("function")?;
                        Some(crate::agent::context::ToolCall {
                            id: tc.get("id").and_then(serde_json::Value::as_str)?.to_string(),
                            r#type: "function".to_string(),
                            name: function
                                .get("name")
                                .and_then(serde_json::Value::as_str)?
                                .to_string(),
                            arguments: function
                                .get("arguments")
                                .and_then(serde_json::Value::as_str)
                                .unwrap_or("{}")
                                .to_string(),
                        })
                    })
                    .collect();
                self.context.add_message(crate::agent::context::Message {
                    role: "assistant".to_string(),
                    content: if response.content.is_empty() {
                        None
                    } else {
                        Some(response.content.clone())
                    },
                    tool_calls: if tool_calls.is_empty() {
                        None
                    } else {
                        Some(tool_calls)
                    },
                    tool_call_id: None,
                    reasoning_content: None,
                });
            } else if !response.content.is_empty() {
                self.context
                    .add_message(crate::agent::context::Message::assistant(&response.content));
            }

            if response.tool_calls.is_empty() {
                self.status = AgentStatus::Completed;
                return SubAgentResult {
                    task_id: self.task_id.clone(),
                    content: response.content,
                    success: true,
                    error: None,
                    tool_calls_count: self.tool_calls_count,
                    turns_used: self.turns_used,
                    files_read: self.files_read.clone(),
                    files_changed: self.files_changed.clone(),
                };
            }

            // Execute tool calls
            let allowed: Option<Vec<String>> = self.config.tools.clone();
            let tool_results = run_tool_batch(
                &response.tool_calls,
                &self.tool_registry,
                allowed.as_deref(),
                Some(300_000),
            )
            .await;

            self.tool_calls_count += response.tool_calls.len();

            for (tc, result) in response.tool_calls.iter().zip(&tool_results) {
                self.track_tool_fact(tc, result);
                self.context.add_message(
                    crate::agent::context::Message::tool_result(&tc.id, result),
                );
            }

            if self.cancelled {
                self.status = AgentStatus::Cancelled;
                self.emit_event("cancelled", HashMap::new());
                return self.make_result(false, Some("Cancelled"));
            }
        }

        // Max turns reached
        let summary = self.build_bridge_summary();
        self.status = AgentStatus::Completed;
        SubAgentResult {
            task_id: self.task_id.clone(),
            content: summary,
            success: true,
            error: Some(format!("Max turns ({}) reached", self.config.max_turns)),
            tool_calls_count: self.tool_calls_count,
            turns_used: self.turns_used,
            files_read: self.files_read.clone(),
            files_changed: self.files_changed.clone(),
        }
    }

    fn get_tools(&self) -> Vec<serde_json::Value> {
        if let Some(tool_names) = &self.config.tools {
            self.tool_registry
                .specs_filtered(Some(tool_names.as_slice()))
        } else {
            self.tool_registry.specs()
        }
    }

    fn track_tool_fact(&mut self, tool_call: &ToolCall, _result: &str) {
        let name = &tool_call.name;
        let args = parse_tool_arguments(name, Some(&tool_call.arguments));
        if let Ok(args) = args {
            let file_path = args
                .get("file_path")
                .or_else(|| args.get("path"))
                .or_else(|| args.get("pattern"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or("");

            if ["Read", "ReadBatch", "Glob", "Grep", "LS"].contains(&name.as_str())
                && !file_path.is_empty()
            {
                self.files_read.push(file_path.to_string());
            } else if ["Write", "Edit", "MultiEdit", "PatchApply", "RevertOwnChanges"]
                .contains(&name.as_str())
                && !file_path.is_empty()
            {
                self.files_changed.push(file_path.to_string());
            }
        }
    }

    fn make_result(&self, success: bool, error: Option<&str>) -> SubAgentResult {
        SubAgentResult {
            task_id: self.task_id.clone(),
            content: String::new(),
            success,
            error: error.map(|s| s.to_string()),
            tool_calls_count: self.tool_calls_count,
            turns_used: self.turns_used,
            files_read: self.files_read.clone(),
            files_changed: self.files_changed.clone(),
        }
    }

    /// Build a summary of the subagent's activity.
    pub fn build_bridge_summary(&self) -> String {
        let mut parts = vec![format!("SubAgent [{}]:", self.task_id)];
        if !self.config.description.is_empty() {
            parts[0] = format!(
                "SubAgent [{}] '{}':",
                self.task_id, self.config.description
            );
        }

        let mut tool_counts: HashMap<String, usize> = HashMap::new();
        let mut final_answer = String::new();
        for msg in &self.context.messages {
            if msg.role == "assistant" {
                if let Some(tcs) = &msg.tool_calls {
                    for tc in tcs {
                        *tool_counts.entry(tc.name.clone()).or_insert(0) += 1;
                    }
                }
                if msg.content.is_some() && msg.tool_calls.is_none() {
                    final_answer = msg.content.as_deref().unwrap_or_default().to_string();
                }
            }
        }

        if !tool_counts.is_empty() {
            let mut items: Vec<(String, usize)> = tool_counts.into_iter().collect();
            items.sort_by(|a, b| a.0.cmp(&b.0));
            let tools_text: Vec<String> = items
                .iter()
                .map(|(n, c)| {
                    if *c > 1 {
                        format!("{n}x{c}")
                    } else {
                        n.clone()
                    }
                })
                .collect();
            parts.push(format!("tools: {}", tools_text.join(", ")));
        }

        if !self.files_changed.is_empty() {
            let mut unique: Vec<String> = self.files_changed.iter().cloned().collect();
            unique.sort();
            unique.dedup();
            parts.push(format!("files: {}", unique.join(", ")));
        }

        if !final_answer.is_empty() {
            let truncated = if final_answer.len() > 300 {
                format!("{}...", &final_answer[..300])
            } else {
                final_answer
            };
            parts.push(format!("result: {truncated}"));
        }

        parts.join("\n")
    }

    fn emit_event(&self, event_type: &str, data: HashMap<String, String>) {
        if let Some(on_event) = &self.on_event {
            on_event(SubAgentEvent {
                task_id: self.task_id.clone(),
                event_type: event_type.to_string(),
                data,
                description: self.config.description.clone(),
                subagent_type: self.config.name.clone(),
            });
        }
    }
}
