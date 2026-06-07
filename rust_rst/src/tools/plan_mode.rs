//! Plan mode tools for switching collaboration modes.
//!
//! Uses a shared `AtomicU8` so tools can read/write the collaboration mode
//! without holding a reference to the Agent. The Agent syncs from this
//! shared state at the start of each processing iteration.

use std::sync::atomic::{AtomicU8, Ordering};

use anyhow::Result;
use async_trait::async_trait;
use serde_json::{Value, json};

use crate::agent::collaboration::CollaborationMode;
use crate::tools::Tool;

/// Shared collaboration mode accessible from tools.
/// 0 = Build, 1 = Plan.
static COLLABORATION_MODE: AtomicU8 = AtomicU8::new(0);

/// Read the current shared collaboration mode.
pub fn get_shared_mode() -> CollaborationMode {
    match COLLABORATION_MODE.load(Ordering::Relaxed) {
        1 => CollaborationMode::Plan,
        _ => CollaborationMode::Build,
    }
}

/// Set the shared collaboration mode.
pub fn set_shared_mode(mode: CollaborationMode) {
    let value = match mode {
        CollaborationMode::Build => 0,
        CollaborationMode::Plan => 1,
    };
    COLLABORATION_MODE.store(value, Ordering::Relaxed);
}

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
        set_shared_mode(CollaborationMode::Plan);
        if reason.is_empty() {
            Ok("Entered Plan mode. Only read-only tools are available. Use /build or ExitPlanMode to return.".to_string())
        } else {
            Ok(format!(
                "Entered Plan mode. Only read-only tools are available. Use /build or ExitPlanMode to return.\nReason: {reason}"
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
            "properties": {
                "plan": {"type": "string", "description": "Optional plan or summary to submit before exiting plan mode"}
            },
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let plan = args.get("plan").and_then(Value::as_str).unwrap_or("");
        set_shared_mode(CollaborationMode::Build);
        if plan.is_empty() {
            Ok("Exited Plan mode. All tools are now available.".to_string())
        } else {
            Ok(format!("Exited Plan mode. Plan submitted:\n\n{plan}\n\nAll tools are now available."))
        }
    }
}
