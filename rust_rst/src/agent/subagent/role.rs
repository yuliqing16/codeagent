//! Agent role loader — resolves role configurations from settings.

use crate::config::AgentRoleEntry;

use super::types::AgentRoleConfig;

/// Loads and resolves agent role configurations.
#[derive(Debug, Clone, Default)]
pub struct AgentRoleLoader {
    roles: Vec<AgentRoleEntry>,
}

impl AgentRoleLoader {
    pub fn new(roles: Vec<AgentRoleEntry>) -> Self {
        Self { roles }
    }

    /// Resolve a role by name. Returns a default "general-purpose" config if not found.
    pub fn resolve(&self, agent_type: &str) -> AgentRoleConfig {
        self.roles
            .iter()
            .find(|role| role.name == agent_type)
            .map(|role| AgentRoleConfig {
                name: role.name.clone(),
                description: role.description.clone(),
                instructions: role.instructions.clone(),
                model: role.model.clone(),
                tools: role.tools.clone(),
                allow_writes: role.allow_writes,
                max_turns: role.max_turns,
                timeout: role.timeout,
                fork_turns: role.fork_turns,
                nickname: role.nickname.clone(),
            })
            .unwrap_or_else(|| AgentRoleConfig {
                name: "general-purpose".to_string(),
                description: String::new(),
                instructions: String::new(),
                model: None,
                tools: None,
                allow_writes: false,
                max_turns: 50,
                timeout: 1800.0,
                fork_turns: None,
                nickname: None,
            })
    }

    /// List available role names.
    pub fn list_names(&self) -> Vec<String> {
        self.roles.iter().map(|r| r.name.clone()).collect()
    }
}
