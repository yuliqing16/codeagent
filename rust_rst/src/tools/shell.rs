use std::path::PathBuf;
use std::time::Duration;

use anyhow::Result;
use async_trait::async_trait;
use regex::Regex;
use serde_json::{Value, json};
use tokio::process::Command;
use tokio::time::timeout;

use crate::tools::Tool;

pub struct BashTool {
    timeout_ms: u64,
    blocked_commands: Vec<String>,
}

impl BashTool {
    pub fn new(timeout_ms: u64, blocked_commands: Vec<String>) -> Self {
        Self {
            timeout_ms,
            blocked_commands,
        }
    }

    fn is_blocked(&self, command: &str) -> bool {
        let normalized = Regex::new(r"\s+")
            .expect("valid whitespace regex")
            .replace_all(&command.trim().to_ascii_lowercase(), " ")
            .to_string();
        let patterns = [
            r"(^|;|&&|\||\|)\s*rm\s+[^|;&]*\s+/\s*$",
            r"(^|;|&&|\||\|)\s*rm\s+-rf\s+/(\s|$)",
            r"(^|;|&&|\||\|)\s*rm\s+-rf\s+\*(\s|$)",
            r"(^|;|&&|\||\|)\s*mkfs(\.| |\s|$)",
            r"(^|;|&&|\||\|)\s*dd\s+(if|of)=/dev/zero(\s|$)",
        ];
        patterns.iter().any(|pattern| {
            Regex::new(pattern)
                .expect("valid blocked command regex")
                .is_match(&normalized)
        }) || self
            .blocked_commands
            .iter()
            .any(|blocked| normalized.contains(&blocked.to_ascii_lowercase()))
    }
}

#[async_trait]
impl Tool for BashTool {
    fn name(&self) -> &str {
        "Bash"
    }

    fn description(&self) -> &str {
        "Executes a bash command as a single shell invocation with optional timeout and working directory."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The command to execute"},
                "timeout": {"type": "number", "description": "Optional timeout in milliseconds"},
                "description": {"type": "string"},
                "workdir": {"type": "string"},
                "run_in_background": {"type": "boolean"}
            },
            "required": ["command"],
            "additionalProperties": false
        })
    }

    fn runs_process(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let command = args.get("command").and_then(Value::as_str).unwrap_or_default();
        if self.is_blocked(command) {
            return Ok(format!("Error: Command blocked for safety: {command}"));
        }
        if args
            .get("run_in_background")
            .and_then(Value::as_bool)
            .unwrap_or(false)
        {
            return Ok("Error: Background task manager not configured".to_string());
        }

        let timeout_ms = args
            .get("timeout")
            .and_then(Value::as_u64)
            .unwrap_or(self.timeout_ms)
            .clamp(1, 600_000);
        let workdir = args.get("workdir").and_then(Value::as_str).map(PathBuf::from);
        if let Some(workdir) = &workdir {
            if !workdir.is_absolute() {
                return Ok(format!(
                    "Error: Working directory must be an absolute path: {}",
                    workdir.display()
                ));
            }
            if !workdir.exists() {
                return Ok(format!("Error: Working directory not found: {}", workdir.display()));
            }
            if !workdir.is_dir() {
                return Ok(format!(
                    "Error: Working directory is not a directory: {}",
                    workdir.display()
                ));
            }
        }

        let mut child = Command::new("bash");
        child.arg("-lc").arg(command);
        if let Some(workdir) = workdir {
            child.current_dir(workdir);
        }
        child.kill_on_drop(true);
        child.stdout(std::process::Stdio::piped());
        child.stderr(std::process::Stdio::piped());

        let child = child.spawn()?;
        let output = match timeout(Duration::from_millis(timeout_ms), child.wait_with_output()).await {
            Ok(output) => output?,
            Err(_) => return Ok(format!("Error: Command timed out after {}s", timeout_ms as f64 / 1000.0)),
        };

        let stdout = String::from_utf8_lossy(&output.stdout);
        let stderr = String::from_utf8_lossy(&output.stderr);
        let mut sections = Vec::new();
        if !stdout.trim().is_empty() {
            sections.push(stdout.trim_end().to_string());
        }
        if !stderr.trim().is_empty() {
            sections.push(format!("--- stderr ---\n{}", stderr.trim_end()));
        }
        sections.push(format!("--- exit code: {} ---", output.status.code().unwrap_or(-1)));
        Ok(sections.join("\n"))
    }
}
