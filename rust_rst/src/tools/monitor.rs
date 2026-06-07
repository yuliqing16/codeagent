//! Monitor tool for background task management.

use std::collections::HashMap;
use std::sync::{Arc, Mutex};

use anyhow::Result;
use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::tools::Tool;

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct BackgroundTask {
    pub id: String,
    pub command: String,
    pub status: String, // "running", "completed", "failed"
    pub stdout: String,
    pub stderr: String,
    pub exit_code: Option<i32>,
}

pub type SharedTaskStore = Arc<Mutex<HashMap<String, BackgroundTask>>>;

pub struct MonitorTool {
    tasks: SharedTaskStore,
}

impl MonitorTool {
    pub fn new() -> Self {
        Self {
            tasks: Arc::new(Mutex::new(HashMap::new())),
        }
    }

    pub fn task_store(&self) -> SharedTaskStore {
        self.tasks.clone()
    }
}

impl Default for MonitorTool {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait]
impl Tool for MonitorTool {
    fn name(&self) -> &str {
        "Monitor"
    }

    fn description(&self) -> &str {
        "Manage background tasks: list running tasks, read output, or stop tasks."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "read", "stop"], "description": "Action to perform"},
                "task_id": {"type": "string", "description": "Task ID for read/stop actions"}
            },
            "required": ["action"],
            "additionalProperties": false
        })
    }

    fn runs_process(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let action = args
            .get("action")
            .and_then(Value::as_str)
            .unwrap_or_default();

        match action {
            "list" => {
                let tasks = self.tasks.lock().unwrap();
                if tasks.is_empty() {
                    return Ok("No background tasks running.".to_string());
                }
                let mut lines = vec!["Background tasks:".to_string()];
                for task in tasks.values() {
                    let status_icon = match task.status.as_str() {
                        "running" => "▶",
                        "completed" => "✔",
                        "failed" => "✖",
                        _ => "?",
                    };
                    lines.push(format!(
                        "  {status_icon} [{}] {} ({})",
                        task.id, task.command, task.status
                    ));
                }
                Ok(lines.join("\n"))
            }
            "read" => {
                let task_id = args
                    .get("task_id")
                    .and_then(Value::as_str)
                    .unwrap_or_default();
                if task_id.is_empty() {
                    return Ok("Error: task_id is required for read action".to_string());
                }
                let tasks = self.tasks.lock().unwrap();
                let Some(task) = tasks.get(task_id) else {
                    return Ok(format!("Error: Task {task_id} not found"));
                };
                let mut result = format!("Task [{}] {} - {}\n", task.id, task.command, task.status);
                if !task.stdout.is_empty() {
                    result.push_str(&format!("--- stdout ---\n{}\n", task.stdout.trim_end()));
                }
                if !task.stderr.is_empty() {
                    result.push_str(&format!("--- stderr ---\n{}\n", task.stderr.trim_end()));
                }
                if let Some(code) = task.exit_code {
                    result.push_str(&format!("--- exit code: {code} ---"));
                }
                Ok(result)
            }
            "stop" => {
                let task_id = args
                    .get("task_id")
                    .and_then(Value::as_str)
                    .unwrap_or_default();
                if task_id.is_empty() {
                    return Ok("Error: task_id is required for stop action".to_string());
                }
                // Mark as stopped (actual process killing is handled by the runtime)
                let mut tasks = self.tasks.lock().unwrap();
                if let Some(task) = tasks.get_mut(task_id) {
                    if task.status == "running" {
                        task.status = "stopped".to_string();
                        Ok(format!("Task {task_id} marked for stop"))
                    } else {
                        Ok(format!("Task {task_id} is not running (status: {})", task.status))
                    }
                } else {
                    Ok(format!("Error: Task {task_id} not found"))
                }
            }
            _ => Ok(format!("Error: Unknown action '{action}'. Use: list, read, stop")),
        }
    }
}
