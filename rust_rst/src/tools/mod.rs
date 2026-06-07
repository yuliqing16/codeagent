mod agent_tool;
mod file_ops;
mod monitor;
pub mod plan_mode;
mod question;
mod search;
mod shell;
mod skill_tool;
pub mod skills;
mod todo;
mod verify;
mod web;

pub use agent_tool::AgentTool;
pub use file_ops::{
    DiffTool, EditTool, FileState, FormatTool, LsTool, MultiEditTool, PatchApplyTool,
    ReadBatchTool, ReadTool, RevertOwnChangesTool, WriteTool,
};
pub use monitor::{BackgroundTask, MonitorTool, SharedTaskStore};
pub use plan_mode::{EnterPlanModeTool, ExitPlanModeTool};
pub use question::AskUserQuestionTool;
pub use search::{GlobTool, GrepTool, RepoMapTool};
pub use shell::BashTool;
pub use skill_tool::SkillTool;
pub use skills::{Skill, SkillConfig, SkillLoader};
pub use todo::{TodoItem, TodoWriteTool};
pub use verify::{VerificationStatus, VerifyTool};
pub use web::{WebFetchTool, WebSearchTool};

use std::collections::BTreeMap;
use std::sync::Arc;

use anyhow::Result;
use async_trait::async_trait;
use serde_json::Value;

/// A marker trait that lets us downcast `dyn Tool` to concrete types.
pub trait AsAny {
    fn as_any(&self) -> &dyn std::any::Any;
}

impl<T: 'static> AsAny for T {
    fn as_any(&self) -> &dyn std::any::Any {
        self
    }
}

#[async_trait]
pub trait Tool: Send + Sync + AsAny {
    fn name(&self) -> &str;
    fn description(&self) -> &str;
    fn parameters(&self) -> Value;

    fn read_only(&self) -> bool {
        false
    }

    fn mutates_files(&self) -> bool {
        false
    }

    fn runs_process(&self) -> bool {
        false
    }

    async fn execute(&self, args: Value) -> Result<String>;

    fn openai_spec(&self) -> Value {
        serde_json::json!({
            "type": "function",
            "function": {
                "name": self.name(),
                "description": self.description(),
                "parameters": self.parameters(),
            }
        })
    }
}

#[derive(Default)]
pub struct ToolRegistry {
    tools: BTreeMap<String, Arc<dyn Tool>>,
}

impl Clone for ToolRegistry {
    fn clone(&self) -> Self {
        Self {
            tools: self.tools.clone(),
        }
    }
}

impl ToolRegistry {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn register<T: Tool + 'static>(&mut self, tool: T) {
        self.tools.insert(tool.name().to_string(), Arc::new(tool));
    }

    pub fn get(&self, name: &str) -> Option<&dyn Tool> {
        self.tools.get(name).map(|tool| tool.as_ref())
    }

    pub fn get_arc(&self, name: &str) -> Option<Arc<dyn Tool>> {
        self.tools.get(name).cloned()
    }

    pub fn list_names(&self) -> Vec<String> {
        self.tools.keys().cloned().collect()
    }

    pub fn specs(&self) -> Vec<Value> {
        self.tools.values().map(|tool| tool.openai_spec()).collect()
    }

    /// Get specs filtered by allowed tool names.
    pub fn specs_filtered(&self, allowed: Option<&[String]>) -> Vec<Value> {
        match allowed {
            Some(allowed) => {
                self.tools
                    .values()
                    .filter(|tool| allowed.iter().any(|a| a == tool.name()))
                    .map(|tool| tool.openai_spec())
                    .collect()
            }
            None => self.specs(),
        }
    }
}
