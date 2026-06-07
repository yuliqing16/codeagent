//! Collaboration mode definitions and tool filtering.

use std::collections::HashSet;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CollaborationMode {
    Build,
    Plan,
}

impl std::fmt::Display for CollaborationMode {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Build => write!(f, "build"),
            Self::Plan => write!(f, "plan"),
        }
    }
}

impl CollaborationMode {
    pub fn from_str(s: &str) -> Option<Self> {
        match s.to_ascii_lowercase().as_str() {
            "build" => Some(Self::Build),
            "plan" => Some(Self::Plan),
            _ => None,
        }
    }
}

/// Tools always available regardless of mode.
const BASE_TOOLS: &[&str] = &[
    "Read",
    "ReadBatch",
    "LS",
    "Glob",
    "Grep",
    "RepoMap",
    "TodoWrite",
    "Diff",
    "Verify",
    "AskUserQuestion",
    "EnterPlanMode",
    "ExitPlanMode",
];

/// Tools available only in Build mode.
#[allow(dead_code)]
const BUILD_ONLY_TOOLS: &[&str] = &[
    "Write",
    "Edit",
    "MultiEdit",
    "PatchApply",
    "RevertOwnChanges",
    "Format",
    "Bash",
    "Agent",
    "Skill",
    "Monitor",
    "WebFetch",
];

/// Tools available in Plan mode (subset of Build).
const PLAN_TOOLS: &[&str] = &["Bash"];

/// Get the set of allowed tool names for a given collaboration mode.
/// Returns `None` if all tools are allowed.
pub fn get_mode_allowed_tools(
    mode: CollaborationMode,
    registered_tools: &[String],
) -> Option<Vec<String>> {
    let registered: HashSet<&str> = registered_tools.iter().map(|s| s.as_str()).collect();
    match mode {
        CollaborationMode::Build => {
            // Build mode allows all tools
            None
        }
        CollaborationMode::Plan => {
            let mut allowed = HashSet::new();
            for tool in BASE_TOOLS {
                if registered.contains(tool) {
                    allowed.insert(tool.to_string());
                }
            }
            for tool in PLAN_TOOLS {
                if registered.contains(tool) {
                    allowed.insert(tool.to_string());
                }
            }
            Some(allowed.into_iter().collect())
        }
    }
}

/// Get system prompts specific to the collaboration mode.
pub fn get_mode_system_prompts(mode: CollaborationMode) -> Vec<String> {
    match mode {
        CollaborationMode::Build => Vec::new(),
        CollaborationMode::Plan => {
            vec![
                "You are in Plan mode. Focus on analysis and planning. \
                 File modifications and code execution are restricted. \
                 Use TodoWrite to create and update plans. \
                 Use AskUserQuestion when you need clarification."
                    .to_string(),
            ]
        }
    }
}
