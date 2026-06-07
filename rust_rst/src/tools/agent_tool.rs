//! Agent tool for spawning sub-agents and waiting for results.
//!
//! Supports two operations:
//! - `Agent` (sync): spawns a sub-agent and blocks until completion
//! - `spawn_agent` / `wait_agents`: async spawn + separate wait

use std::sync::Arc;

use anyhow::Result;
use async_trait::async_trait;
use serde_json::{Value, json};

use crate::agent::subagent::SubAgentSystem;
use crate::tools::Tool;

/// A tool that interfaces with the sub-agent system.
///
/// When the `subagent_system` field is `None`, the tool falls back to
/// returning a placeholder message. The runtime layer should inject the
/// real `SubAgentSystem` after construction.
pub struct AgentTool {
    subagent_system: Option<Arc<SubAgentSystem>>,
}

impl AgentTool {
    pub fn new() -> Self {
        Self {
            subagent_system: None,
        }
    }

    pub fn with_subagent_system(system: Arc<SubAgentSystem>) -> Self {
        Self {
            subagent_system: Some(system),
        }
    }

    pub fn set_subagent_system(&mut self, system: Arc<SubAgentSystem>) {
        self.subagent_system = Some(system);
    }
}

impl Default for AgentTool {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait]
impl Tool for AgentTool {
    fn name(&self) -> &str {
        "Agent"
    }

    fn description(&self) -> &str {
        "Spawn an isolated sub-agent to work on a specific task. The sub-agent has its own context and tool access. By default, sub-agents can only read files. Set allow_writes=true to permit file modifications and command execution."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "The task description for the sub-agent"},
                "allow_writes": {"type": "boolean", "description": "Whether the sub-agent can modify files (default: false)"},
                "model": {"type": "string", "description": "Optional model override for the sub-agent"},
                "tools": {"type": "array", "items": {"type": "string"}, "description": "Optional list of allowed tool names"},
                "agent_type": {"type": "string", "description": "Optional agent role type (e.g. 'general-purpose', 'code-review')"}
            },
            "required": ["prompt"],
            "additionalProperties": false
        })
    }

    fn runs_process(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let prompt = args.get("prompt").and_then(Value::as_str).unwrap_or_default();
        if prompt.is_empty() {
            return Ok("Error: prompt is required".to_string());
        }

        let allow_writes = args.get("allow_writes").and_then(Value::as_bool);
        let agent_type = args
            .get("agent_type")
            .and_then(Value::as_str)
            .unwrap_or("general-purpose");

        let Some(system) = &self.subagent_system else {
            return Ok(
                "Error: SubAgent system not available. Agent tool requires runtime initialization."
                    .to_string(),
            );
        };

        // Spawn the sub-agent, passing allow_writes override if specified
        let handle = match system.spawn(prompt, agent_type, allow_writes).await {
            Ok(handle) => handle,
            Err(e) => return Ok(format!("Error spawning sub-agent: {e}")),
        };

        let task_id = handle.task_id.clone();

        // Wait for completion (sync sub-agent call)
        let result = system.wait_completion(&task_id, 1800.0).await;

        // Format the result
        let mut parts = vec![format!("Agent [{}]:", task_id)];
        if !result.content.is_empty() {
            // Truncate very long results
            let content = if result.content.len() > 8000 {
                format!("{}...\n[Output truncated: {} characters total]", &result.content[..8000], result.content.len())
            } else {
                result.content.clone()
            };
            parts.push(content);
        }
        if !result.success {
            if let Some(error) = &result.error {
                parts.push(format!("Error: {error}"));
            }
        }
        parts.push(format!(
            "Turns: {} | Tool calls: {} | Files read: {} | Files changed: {}",
            result.turns_used,
            result.tool_calls_count,
            result.files_read.len(),
            result.files_changed.len(),
        ));

        Ok(parts.join("\n"))
    }
}
