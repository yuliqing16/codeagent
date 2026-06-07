//! Core data types for the subagent system.

use std::collections::HashSet;

use serde::{Deserialize, Serialize};

/// Status of a subagent.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AgentStatus {
    Pending,
    Initializing,
    Running,
    Waiting,
    Completed,
    Errored,
    Cancelled,
    TimedOut,
}

impl std::fmt::Display for AgentStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Pending => write!(f, "pending"),
            Self::Initializing => write!(f, "initializing"),
            Self::Running => write!(f, "running"),
            Self::Waiting => write!(f, "waiting"),
            Self::Completed => write!(f, "completed"),
            Self::Errored => write!(f, "errored"),
            Self::Cancelled => write!(f, "cancelled"),
            Self::TimedOut => write!(f, "timed_out"),
        }
    }
}

/// Configuration for an agent role.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AgentRoleConfig {
    pub name: String,
    #[serde(default)]
    pub description: String,
    #[serde(default)]
    pub instructions: String,
    #[serde(default)]
    pub model: Option<String>,
    #[serde(default)]
    pub tools: Option<Vec<String>>,
    #[serde(default)]
    pub allow_writes: bool,
    #[serde(default = "default_max_turns")]
    pub max_turns: u64,
    #[serde(default = "default_timeout")]
    pub timeout: f64,
    #[serde(default)]
    pub fork_turns: Option<u64>,
    #[serde(default)]
    pub nickname: Option<String>,
}

fn default_max_turns() -> u64 {
    50
}

fn default_timeout() -> f64 {
    1800.0
}

/// A handle to a running subagent task.
#[derive(Debug, Clone)]
pub struct SubAgentTaskHandle {
    pub task_id: String,
    pub path: String,
    pub status: AgentStatus,
}

/// The result produced by a completed subagent.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SubAgentResult {
    pub task_id: String,
    pub content: String,
    pub success: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
    #[serde(default)]
    pub tool_calls_count: usize,
    #[serde(default)]
    pub turns_used: usize,
    #[serde(default)]
    pub files_read: Vec<String>,
    #[serde(default)]
    pub files_changed: Vec<String>,
}

/// An event emitted during subagent execution.
#[derive(Debug, Clone)]
pub struct SubAgentEvent {
    pub task_id: String,
    pub event_type: String,
    pub data: std::collections::HashMap<String, String>,
    pub description: String,
    pub subagent_type: String,
}

/// A message between agents.
#[derive(Debug, Clone)]
pub struct InterAgentMessage {
    pub source_id: String,
    pub target_id: String,
    pub content: String,
    pub trigger_turn: bool,
}

/// Tools that are always excluded from subagent tool lists.
pub const ALWAYS_EXCLUDED_TOOLS: &[&str] = &[
    "Agent",
    "spawn_agent",
    "wait_agents",
    "send_message",
    "followup_task",
    "close_agent",
    "list_agents",
    "AskUserQuestion",
    "EnterPlanMode",
    "ExitPlanMode",
    "Skill",
    "activate_skill",
    "Monitor",
];

/// Returns whether a tool name is always excluded for subagents.
pub fn is_always_excluded(tool_name: &str) -> bool {
    ALWAYS_EXCLUDED_TOOLS.contains(&tool_name)
}

/// Compute the effective tool names for a subagent, filtering out excluded
/// and write/process tools when `allow_writes` is false.
pub fn effective_tool_names(
    registered: &[String],
    requested: Option<&[String]>,
    allow_writes: bool,
    is_write_or_process: &dyn Fn(&str) -> bool,
) -> Vec<String> {
    let names: Vec<&str> = if let Some(requested) = requested {
        requested.iter().map(|s| s.as_str()).collect()
    } else {
        registered.iter().map(|s| s.as_str()).collect()
    };

    let mut effective = Vec::new();
    let mut seen = HashSet::new();
    for name in names {
        if seen.contains(name) {
            continue;
        }
        seen.insert(name.to_string());
        if is_always_excluded(name) {
            continue;
        }
        if !allow_writes && is_write_or_process(name) {
            continue;
        }
        effective.push(name.to_string());
    }
    effective
}
