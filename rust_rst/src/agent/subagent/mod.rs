//! SubAgent system — isolated agent threads with lifecycle management.

mod channel;
mod context;
mod lifecycle;
mod manager;
mod registry;
mod role;
mod spawn_tree;
mod thread;
mod types;

pub use channel::MessageChannel;
pub use context::ForkContext;
pub use lifecycle::{is_terminal, validate_transition};
pub use manager::SubAgentSystem;
pub use role::AgentRoleLoader;
pub use spawn_tree::SpawnTree;
pub use thread::SubAgentThread;
pub use types::{AgentRoleConfig, AgentStatus, InterAgentMessage, SubAgentEvent, SubAgentResult, SubAgentTaskHandle};
