//! Minimal repeatable evaluation runner for coding-agent tasks

use std::path::{Path, PathBuf};
use std::fs;

use serde::{Deserialize, Serialize};

/// Evaluation task definition
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct EvalTask {
    pub id: String,
    pub prompt: String,
    pub workdir: String,
    #[serde(default)]
    pub verify_command: String,
}

/// Result of an evaluation task
#[derive(Debug, Clone, Serialize)]
pub struct EvalResult {
    pub id: String,
    pub success: bool,
    pub response: String,
    pub verification_status: String,
    pub verification_output: String,
}

/// Agent factory function type
pub type AgentFactory = fn(&EvalTask) -> Box<dyn Agent + Send + Sync>;

/// Trait for agent implementations
#[async_trait::async_trait]
pub trait Agent {
    async fn run_task(&self, prompt: &str) -> String;
}

/// Run a list of evaluation tasks
pub async fn run_eval_tasks<A: Agent + Send + Sync>(
    tasks: &[EvalTask],
    agent_factory: impl Fn(&EvalTask) -> A,
) -> Vec<EvalResult> {
    let mut results = Vec::new();
    
    for task in tasks {
        let agent = agent_factory(task);
        let response = agent.run_task(&task.prompt).await;
        
        // Run verification
        let (verification_status, verification_output) = 
            run_verification(&task.workdir, &task.verify_command).await;
        
        results.push(EvalResult {
            id: task.id.clone(),
            success: verification_status == "passed",
            response,
            verification_status,
            verification_output,
        });
    }
    
    results
}

/// Run verification command
async fn run_verification(workdir: &str, command: &str) -> (String, String) {
    if command.is_empty() {
        return ("skipped".to_string(), "No verification command specified".to_string());
    }

    let workdir_path = Path::new(workdir);
    
    match tokio::process::Command::new("sh")
        .arg("-c")
        .arg(command)
        .current_dir(workdir_path)
        .output()
        .await
    {
        Ok(output) => {
            let status = if output.status.success() {
                "passed"
            } else {
                "failed"
            };
            let output_text = [
                String::from_utf8_lossy(&output.stdout),
                String::from_utf8_lossy(&output.stderr),
            ].join("\n");
            (status.to_string(), output_text.trim().to_string())
        }
        Err(e) => (
            "error".to_string(),
            format!("Failed to execute verification command: {}", e),
        ),
    }
}

/// Load evaluation tasks from a JSONL or JSON file
pub fn load_eval_tasks(path: &Path) -> Result<Vec<EvalTask>, String> {
    let extension = path.extension()
        .and_then(|e| e.to_str())
        .ok_or_else(|| format!("Unsupported eval task format: no extension"))?;

    match extension {
        "jsonl" => {
            let content = fs::read_to_string(path)
                .map_err(|e| format!("Failed to read file: {}", e))?;
            
            let mut tasks = Vec::new();
            for line in content.lines() {
                let line = line.trim();
                if line.is_empty() {
                    continue;
                }
                let task: EvalTask = serde_json::from_str(line)
                    .map_err(|e| format!("Failed to parse JSONL line: {}", e))?;
                tasks.push(task);
            }
            Ok(tasks)
        }
        "json" => {
            let content = fs::read_to_string(path)
                .map_err(|e| format!("Failed to read file: {}", e))?;
            
            // Try parsing as array first
            if let Ok(tasks) = serde_json::from_str::<Vec<EvalTask>>(&content) {
                return Ok(tasks);
            }
            
            // Try parsing as object with "tasks" field
            #[derive(Deserialize)]
            struct TaskFile {
                tasks: Vec<EvalTask>,
            }
            
            let file: TaskFile = serde_json::from_str(&content)
                .map_err(|e| format!("Failed to parse JSON: {}", e))?;
            Ok(file.tasks)
        }
        _ => Err(format!("Unsupported eval task format: .{}", extension)),
    }
}

/// Format evaluation report as string
pub fn format_eval_report(results: &[EvalResult]) -> String {
    let passed = results.iter().filter(|r| r.success).count();
    let failed = results.len() - passed;
    
    let mut lines = vec![
        "CodeFlow Eval Report".to_string(),
        format!("Tasks: {}", results.len()),
        format!("Passed: {}", passed),
        format!("Failed: {}", failed),
        String::new(),
    ];
    
    for result in results {
        let status = if result.success {
            "passed".to_string()
        } else {
            result.verification_status.clone()
        };
        lines.push(format!("- {} {}", result.id, status));
    }
    
    lines.join("\n")
}

/// Write evaluation report to a file
pub fn write_eval_report(path: &Path, results: &[EvalResult]) -> Result<PathBuf, String> {
    let report = format_eval_report(results);
    
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)
            .map_err(|e| format!("Failed to create directory: {}", e))?;
    }
    
    fs::write(path, format!("{}\n", report))
        .map_err(|e| format!("Failed to write report: {}", e))?;
    
    Ok(path.to_path_buf())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use tempfile::TempDir;

    struct MockAgent;

    #[async_trait::async_trait]
    impl Agent for MockAgent {
        async fn run_task(&self, _prompt: &str) -> String {
            "Mock response".to_string()
        }
    }

    #[tokio::test]
    async fn test_run_eval_tasks() {
        let tasks = vec![
            EvalTask {
                id: "test-1".to_string(),
                prompt: "Test prompt".to_string(),
                workdir: "/tmp".to_string(),
                verify_command: "echo hello".to_string(),
            },
        ];

        let results = run_eval_tasks(&tasks, |_| MockAgent).await;
        assert_eq!(results.len(), 1);
        assert_eq!(results[0].id, "test-1");
        assert_eq!(results[0].response, "Mock response");
        assert_eq!(results[0].verification_status, "passed");
    }

    #[test]
    fn test_load_eval_tasks_jsonl() {
        let temp_dir = TempDir::new().unwrap();
        let file_path = temp_dir.path().join("tasks.jsonl");
        
        let content = r#"{"id": "task-1", "prompt": "Do something", "workdir": "/tmp"}
{"id": "task-2", "prompt": "Do another thing", "workdir": "/tmp", "verify_command": "ls"}"#;
        fs::write(&file_path, content).unwrap();

        let tasks = load_eval_tasks(&file_path).unwrap();
        assert_eq!(tasks.len(), 2);
        assert_eq!(tasks[0].id, "task-1");
        assert_eq!(tasks[1].id, "task-2");
    }

    #[test]
    fn test_load_eval_tasks_json() {
        let temp_dir = TempDir::new().unwrap();
        let file_path = temp_dir.path().join("tasks.json");
        
        let content = r#"{
            "tasks": [
                {"id": "task-1", "prompt": "Do something", "workdir": "/tmp"},
                {"id": "task-2", "prompt": "Do another thing", "workdir": "/tmp"}
            ]
        }"#;
        fs::write(&file_path, content).unwrap();

        let tasks = load_eval_tasks(&file_path).unwrap();
        assert_eq!(tasks.len(), 2);
    }

    #[test]
    fn test_format_eval_report() {
        let results = vec![
            EvalResult {
                id: "task-1".to_string(),
                success: true,
                response: "OK".to_string(),
                verification_status: "passed".to_string(),
                verification_output: "".to_string(),
            },
            EvalResult {
                id: "task-2".to_string(),
                success: false,
                response: "Error".to_string(),
                verification_status: "failed".to_string(),
                verification_output: "Error output".to_string(),
            },
        ];

        let report = format_eval_report(&results);
        assert!(report.contains("Tasks: 2"));
        assert!(report.contains("Passed: 1"));
        assert!(report.contains("Failed: 1"));
        assert!(report.contains("- task-1 passed"));
        assert!(report.contains("- task-2 failed"));
    }
}
