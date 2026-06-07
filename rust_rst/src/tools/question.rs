//! Ask user question tool for interactive clarification.

use anyhow::Result;
use async_trait::async_trait;
use serde_json::{Value, json};

use crate::tools::Tool;

pub struct AskUserQuestionTool;

impl AskUserQuestionTool {
    pub fn new() -> Self {
        Self
    }
}

impl Default for AskUserQuestionTool {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait]
impl Tool for AskUserQuestionTool {
    fn name(&self) -> &str {
        "AskUserQuestion"
    }

    fn description(&self) -> &str {
        "Ask the user a question to clarify requirements or choose between options."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "The question to ask"},
                "options": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "description": {"type": "string"}
                        },
                        "required": ["label"],
                        "additionalProperties": false
                    },
                    "description": "Available options for the user"
                },
                "allow_custom": {"type": "boolean", "description": "Whether the user can provide a custom answer"}
            },
            "required": ["question"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let question = args
            .get("question")
            .and_then(Value::as_str)
            .unwrap_or_default();

        if question.is_empty() {
            return Ok("Error: question is required".to_string());
        }

        let options: Vec<Value> = args
            .get("options")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();

        let allow_custom = args
            .get("allow_custom")
            .and_then(Value::as_bool)
            .unwrap_or(true);

        // In headless/REPL mode, we can't actually ask the user interactively.
        // Return a formatted question that the runtime can present to the user.
        let mut result = format!("Question: {question}");
        if !options.is_empty() {
            result.push_str("\n\nOptions:");
            for (i, option) in options.iter().enumerate() {
                let label = option
                    .get("label")
                    .and_then(Value::as_str)
                    .unwrap_or_default();
                let description = option
                    .get("description")
                    .and_then(Value::as_str)
                    .unwrap_or_default();
                if description.is_empty() {
                    result.push_str(&format!("\n  {}. {}", i + 1, label));
                } else {
                    result.push_str(&format!("\n  {}. {} - {}", i + 1, label, description));
                }
            }
        }
        if allow_custom {
            result.push_str("\n\nYou can also provide a custom answer.");
        }

        // Note: In TUI mode, the runtime intercepts this and presents a decision card.
        // In headless mode, the model sees this as the tool result and should reason
        // about what the user likely wants or ask for clarification via text.
        result.push_str(
            "\n\n[Non-interactive mode: please provide your answer in your next message]",
        );

        Ok(result)
    }
}
