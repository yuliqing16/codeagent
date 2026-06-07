use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant, SystemTime};

use anyhow::Result;
use async_trait::async_trait;
use serde_json::{Value, json};
use tokio::process::Command;
use tokio::time::timeout;

use crate::tools::Tool;

#[derive(Debug, Clone, PartialEq)]
pub struct VerificationStatus {
    pub last_status: String,
    pub last_command: String,
    pub last_output: String,
    pub last_elapsed_ms: f64,
    pub updated_at: Option<SystemTime>,
}

impl Default for VerificationStatus {
    fn default() -> Self {
        Self {
            last_status: "not_run".to_string(),
            last_command: String::new(),
            last_output: String::new(),
            last_elapsed_ms: 0.0,
            updated_at: None,
        }
    }
}

pub struct VerifyTool {
    workspace_root: PathBuf,
    tracker: Arc<Mutex<VerificationStatus>>,
    default_timeout_ms: u64,
}

impl VerifyTool {
    pub fn new(workspace_root: impl Into<PathBuf>, default_timeout_ms: u64) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            tracker: Arc::new(Mutex::new(VerificationStatus::default())),
            default_timeout_ms,
        }
    }

    pub fn status(&self) -> VerificationStatus {
        self.tracker.lock().map(|status| status.clone()).unwrap_or_default()
    }

    fn record(&self, status: &str, command: &str, output: &str, elapsed_ms: f64) {
        if let Ok(mut tracker) = self.tracker.lock() {
            tracker.last_status = status.to_string();
            tracker.last_command = command.to_string();
            tracker.last_output = output.to_string();
            tracker.last_elapsed_ms = elapsed_ms;
            tracker.updated_at = Some(SystemTime::now());
        }
    }

    fn discover_command(workdir: &Path) -> String {
        if (workdir.join("pytest.ini").exists() || workdir.join("pyproject.toml").exists())
            && workdir.join("tests").is_dir()
        {
            return "python -m pytest tests/ -q".to_string();
        }
        if workdir.join("package.json").exists() {
            return "npm test".to_string();
        }
        if workdir.join("Cargo.toml").exists() {
            return "cargo test".to_string();
        }
        if workdir.join("go.mod").exists() {
            return "go test ./...".to_string();
        }
        String::new()
    }
}

#[async_trait]
impl Tool for VerifyTool {
    fn name(&self) -> &str {
        "Verify"
    }

    fn description(&self) -> &str {
        "Runs a verification command, usually tests or type checks, and records whether it passed."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "workdir": {"type": "string"},
                "timeout": {"type": "number"}
            },
            "additionalProperties": false
        })
    }

    fn runs_process(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let workdir = args
            .get("workdir")
            .and_then(Value::as_str)
            .map(PathBuf::from)
            .unwrap_or_else(|| self.workspace_root.clone());
        if !workdir.exists() {
            return Ok(format!("Error: Working directory not found: {}", workdir.display()));
        }
        if !workdir.is_dir() {
            return Ok(format!("Error: Working directory is not a directory: {}", workdir.display()));
        }
        let display_command = args
            .get("command")
            .and_then(Value::as_str)
            .map(ToString::to_string)
            .unwrap_or_else(|| Self::discover_command(&workdir));
        if display_command.is_empty() {
            self.record("not_run", "", "No verification command discovered.", 0.0);
            return Ok("Verification: not_run\nNo verification command discovered.".to_string());
        }
        let timeout_ms = args
            .get("timeout")
            .and_then(Value::as_u64)
            .unwrap_or(self.default_timeout_ms)
            .clamp(1, 1_800_000);
        let started = Instant::now();
        let mut command = Command::new("bash");
        command.arg("-lc").arg(&display_command).current_dir(&workdir);
        command.stdout(std::process::Stdio::piped());
        command.stderr(std::process::Stdio::piped());
        command.kill_on_drop(true);
        let child = command.spawn()?;
        let output = match timeout(Duration::from_millis(timeout_ms), child.wait_with_output()).await {
            Ok(output) => output?,
            Err(_) => {
                let elapsed_ms = started.elapsed().as_secs_f64() * 1000.0;
                let output = format!("Error: Verification timed out after {timeout_ms}ms");
                self.record("timeout", &display_command, &output, elapsed_ms);
                return Ok(format!("Verification: timeout\nCommand: {display_command}\n{output}"));
            }
        };
        let elapsed_ms = started.elapsed().as_secs_f64() * 1000.0;
        let stdout = String::from_utf8_lossy(&output.stdout);
        let stderr = String::from_utf8_lossy(&output.stderr);
        let mut sections = Vec::new();
        if !stdout.trim().is_empty() {
            sections.push(stdout.trim_end().to_string());
        }
        if !stderr.trim().is_empty() {
            sections.push(format!("--- stderr ---\n{}", stderr.trim_end()));
        }
        let code = output.status.code().unwrap_or(-1);
        sections.push(format!("--- exit code: {code} ---"));
        let output_text = sections.join("\n");
        let status = if output.status.success() { "passed" } else { "failed" };
        self.record(status, &display_command, &output_text, elapsed_ms);
        Ok(format!(
            "Verification: {status}\nCommand: {display_command}\nElapsed: {elapsed_ms:.1}ms\n{output_text}"
        ))
    }
}
