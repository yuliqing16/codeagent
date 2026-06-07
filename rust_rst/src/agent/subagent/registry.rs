//! Agent registry — slot management, depth/thread limits.

use std::collections::HashMap;
use std::sync::Arc;

use tokio::sync::{Semaphore, broadcast};

use super::spawn_tree::SpawnTree;
use super::types::{AgentStatus, SubAgentTaskHandle};

/// A slot in the registry, holding the thread and its completion signal.
#[derive(Debug)]
pub struct AgentSlot {
    pub status: AgentStatus,
    pub cancel_token: tokio_util::sync::CancellationToken,
}

/// Registry managing concurrent subagent slots.
#[derive(Debug)]
pub struct AgentRegistry {
    #[allow(dead_code)]
    pub max_threads: usize,
    pub max_depth: usize,
    slots: HashMap<String, AgentSlot>,
    semaphore: Arc<Semaphore>,
    completed: HashMap<String, broadcast::Sender<()>>,
    tree: SpawnTree,
}

impl AgentRegistry {
    pub fn new(max_threads: usize, max_depth: usize) -> Self {
        Self {
            max_threads,
            max_depth,
            slots: HashMap::new(),
            semaphore: Arc::new(Semaphore::new(max_threads)),
            completed: HashMap::new(),
            tree: SpawnTree::new(),
        }
    }

    /// Reserve a slot for a new agent. Returns the task_id.
    pub async fn reserve(&mut self, parent_id: Option<&str>, _agent_type: &str) -> anyhow::Result<String> {
        if let Some(pid) = parent_id {
            let depth = self.tree.depth(pid) + 1;
            if depth > self.max_depth {
                anyhow::bail!("Agent depth limit reached. Solve the task yourself.");
            }
        }

        let _permit = self.semaphore.acquire().await?;

        let task_id = format!("{:08x}", rand::random::<u32>());
        let cancel_token = tokio_util::sync::CancellationToken::new();
        let (tx, _) = broadcast::channel::<()>(1);

        self.slots.insert(task_id.clone(), AgentSlot {
            status: AgentStatus::Pending,
            cancel_token,
        });
        self.completed.insert(task_id.clone(), tx);
        self.tree.add_edge(parent_id, &task_id);

        Ok(task_id)
    }

    /// Register an agent thread in a previously reserved slot.
    pub fn register(&mut self, task_id: &str) {
        if let Some(slot) = self.slots.get_mut(task_id) {
            slot.status = AgentStatus::Initializing;
        }
    }

    /// Unregister an agent, releasing its slot.
    pub fn unregister(&mut self, task_id: &str) {
        // Signal completion
        if let Some(tx) = self.completed.remove(task_id) {
            let _ = tx.send(());
        }

        // Cancel children recursively
        let child_ids = self.tree.children_of(task_id);
        for child_id in child_ids {
            self.unregister(&child_id);
        }

        self.slots.remove(task_id);
        self.tree.remove_node(task_id);

        // Release semaphore
        self.semaphore.add_permits(1);
    }

    /// Cancel an agent subtree.
    pub fn cancel_subtree(&mut self, task_id: &str) {
        let child_ids = self.tree.children_of(task_id);
        for child_id in child_ids {
            self.cancel_subtree(&child_id);
        }

        if let Some(slot) = self.slots.get(task_id) {
            slot.cancel_token.cancel();
        }

        self.unregister(task_id);
    }

    /// Update the status of a slot.
    #[allow(dead_code)]
    pub fn update_status(&mut self, task_id: &str, status: AgentStatus) {
        if let Some(slot) = self.slots.get_mut(task_id) {
            slot.status = status;
        }
    }

    /// Get the status of a slot.
    #[allow(dead_code)]
    pub fn get_status(&self, task_id: &str) -> Option<AgentStatus> {
        self.slots.get(task_id).map(|s| s.status)
    }

    /// Get the cancel token for a slot.
    #[allow(dead_code)]
    pub fn get_cancel_token(&self, task_id: &str) -> Option<tokio_util::sync::CancellationToken> {
        self.slots.get(task_id).map(|s| s.cancel_token.clone())
    }

    /// Get a completion receiver for a slot.
    pub fn get_completion_rx(&self, task_id: &str) -> Option<broadcast::Receiver<()>> {
        self.completed.get(task_id).map(|tx| tx.subscribe())
    }

    /// Get a handle for a slot.
    pub fn get_handle(&self, task_id: &str) -> Option<SubAgentTaskHandle> {
        let status = self.slots.get(task_id).map(|s| s.status).unwrap_or(AgentStatus::Pending);
        let path = self.build_path(task_id);
        Some(SubAgentTaskHandle {
            task_id: task_id.to_string(),
            path,
            status,
        })
    }

    /// List active agent handles.
    pub fn list_active(&self) -> Vec<SubAgentTaskHandle> {
        self.slots.keys().filter_map(|id| self.get_handle(id)).collect()
    }

    /// Check if a slot exists.
    #[allow(dead_code)]
    pub fn contains(&self, task_id: &str) -> bool {
        self.slots.contains_key(task_id)
    }

    fn build_path(&self, task_id: &str) -> String {
        let mut parts = vec![task_id.to_string()];
        let mut current = task_id;
        while let Some(parent) = self.tree.parent_of(current) {
            parts.push(parent.to_string());
            current = parent;
        }
        parts.reverse();
        parts.join("/")
    }
}
