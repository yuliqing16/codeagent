//! Plan mode tools for switching collaboration modes.

use anyhow::Result;
use async_trait::async_trait;
use serde_json::{Value, json};

use crate::tools::Tool;

pub struct EnterPlanModeTool;

impl EnterPlanModeTool {
    pub fn new() -> Self {
        Self
    }
}

impl Default for EnterPlanModeTool {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait]
impl Tool for EnterPlanModeTool {
    fn name(&self) -> &str {
        "EnterPlanMode"
    }

    fn description(&self) -> &str {
        "Switch to Plan mode where file modifications are restricted and the focus is on analysis and planning."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Reason for entering plan mode"}
            },
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let reason = args
            .get("reason")
            .and_then(Value::as_str)
            .unwrap_or_default();
        if reason.is_empty() {
            Ok("Switched to Plan mode. File modifications are now restricted.".to_string())
        } else {
            Ok(format!(
                "Switched to Plan mode. File modifications are now restricted.\nReason: {reason}"
            ))
        }
    }
}

pub struct ExitPlanModeTool;

impl ExitPlanModeTool {
    pub fn new() -> Self {
        Self
    }
}

impl Default for ExitPlanModeTool {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait]
impl Tool for ExitPlanModeTool {
    fn name(&self) -> &str {
        "ExitPlanMode"
    }

    fn description(&self) -> &str {
        "Switch back to Build mode where all tools are available."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {},
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, _args: Value) -> Result<String> {
        Ok("Switched to Build mode. All tools are now available.".to_string())
    }
}
