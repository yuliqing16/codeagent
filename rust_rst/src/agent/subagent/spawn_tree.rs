//! Spawn tree — tracks parent-child relationships between agents.

use std::collections::{HashMap, HashSet};

/// A tree tracking which agents spawned which other agents.
#[derive(Debug, Clone, Default)]
pub struct SpawnTree {
    /// Map from child_id to parent_id.
    parent: HashMap<String, Option<String>>,
    /// Map from parent_id to set of child_ids.
    children: HashMap<String, HashSet<String>>,
}

impl SpawnTree {
    pub fn new() -> Self {
        Self::default()
    }

    /// Add an edge from `parent_id` to `child_id`.
    /// If `parent_id` is None, the child is a root agent.
    pub fn add_edge(&mut self, parent_id: Option<&str>, child_id: &str) {
        self.parent.insert(child_id.to_string(), parent_id.map(|s| s.to_string()));
        if let Some(pid) = parent_id {
            self.children.entry(pid.to_string()).or_default().insert(child_id.to_string());
        }
    }

    /// Get the parent of a node.
    pub fn parent_of(&self, id: &str) -> Option<&str> {
        self.parent.get(id).and_then(|p| p.as_deref())
    }

    /// Get the children of a node.
    pub fn children_of(&self, id: &str) -> Vec<String> {
        self.children
            .get(id)
            .map(|set| set.iter().cloned().collect())
            .unwrap_or_default()
    }

    /// Get the depth of a node (root nodes have depth 0).
    pub fn depth(&self, id: &str) -> usize {
        let mut depth = 0;
        let mut current = id;
        while let Some(parent) = self.parent_of(current) {
            depth += 1;
            current = parent;
        }
        depth
    }

    /// Remove a node and all its descendants from the tree.
    pub fn remove_node(&mut self, id: &str) {
        // Remove from parent's children set
        if let Some(Some(parent_id)) = self.parent.remove(id) {
            if let Some(children) = self.children.get_mut(&parent_id) {
                children.remove(id);
            }
        }
        // Remove children recursively
        let child_ids: Vec<String> = self.children.get(id)
            .map(|set| set.iter().cloned().collect())
            .unwrap_or_default();
        for child_id in child_ids {
            self.remove_node(&child_id);
        }
        self.children.remove(id);
    }
}
