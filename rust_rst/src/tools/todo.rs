use std::sync::{Arc, Mutex};

use anyhow::Result;
use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::tools::Tool;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TodoItem {
    pub id: String,
    pub content: String,
    pub status: String,
}

#[derive(Clone, Default)]
pub struct TodoWriteTool {
    todos: Arc<Mutex<Vec<TodoItem>>>,
}

impl TodoWriteTool {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn get_todos(&self) -> Vec<TodoItem> {
        self.todos.lock().map(|todos| todos.clone()).unwrap_or_default()
    }

    pub fn clear(&self) {
        if let Ok(mut todos) = self.todos.lock() {
            todos.clear();
        }
    }
}

#[async_trait]
impl Tool for TodoWriteTool {
    fn name(&self) -> &str {
        "TodoWrite"
    }

    fn description(&self) -> &str {
        "Create or replace an optional task list for the current coding session."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string", "minLength": 1},
                            "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
                            "id": {"type": "string"}
                        },
                        "required": ["content", "status", "id"],
                        "additionalProperties": false
                    }
                }
            },
            "required": ["todos"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let Some(items) = args.get("todos").and_then(Value::as_array) else {
            return Ok("Error: Missing required field: todos".to_string());
        };
        let mut todos = Vec::new();
        let mut seen = std::collections::HashSet::new();
        for item in items {
            let Some(content) = item.get("content").and_then(Value::as_str) else {
                return Ok(format!("Error: Missing required fields in todo item: {item}"));
            };
            let Some(status) = item.get("status").and_then(Value::as_str) else {
                return Ok(format!("Error: Missing required fields in todo item: {item}"));
            };
            let Some(id) = item.get("id").and_then(Value::as_str) else {
                return Ok(format!("Error: Missing required fields in todo item: {item}"));
            };
            if !["pending", "in_progress", "completed"].contains(&status) {
                return Ok(format!(
                    "Error: Invalid status '{status}'. Must be one of: pending, in_progress, completed"
                ));
            }
            if !seen.insert(id.to_string()) {
                return Ok(format!("Error: Duplicate todo ID: {id}"));
            }
            todos.push(TodoItem {
                id: id.to_string(),
                content: content.to_string(),
                status: status.to_string(),
            });
        }

        if let Ok(mut stored) = self.todos.lock() {
            *stored = todos.clone();
        }
        if todos.is_empty() {
            return Ok("Todo list cleared.".to_string());
        }
        Ok(format_todo_plan(&todos))
    }
}

fn format_todo_plan(todos: &[TodoItem]) -> String {
    let mut lines = vec!["Updated Plan".to_string()];
    for (index, item) in todos.iter().enumerate() {
        let branch = if index == 0 { "  └ " } else { "    " };
        let status_icon = if item.status == "completed" { "✔" } else { "□" };
        lines.push(format!("{branch}{status_icon} {}", item.content));
    }
    lines.join("\n")
}
