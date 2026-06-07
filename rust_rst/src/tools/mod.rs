mod file_ops;
mod search;
mod shell;
mod todo;
mod verify;

pub use file_ops::{
    DiffTool, EditTool, FileState, FormatTool, LsTool, MultiEditTool, PatchApplyTool,
    ReadBatchTool, ReadTool, RevertOwnChangesTool, WriteTool,
};
pub use search::{GlobTool, GrepTool, RepoMapTool};
pub use shell::BashTool;
pub use todo::{TodoItem, TodoWriteTool};
pub use verify::{VerificationStatus, VerifyTool};

use std::collections::BTreeMap;
use std::sync::Arc;

use anyhow::Result;
use async_trait::async_trait;
use serde_json::Value;

#[async_trait]
pub trait Tool: Send + Sync {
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
}
