//! Async message queues for inter-agent communication.

use tokio::sync::mpsc;

use super::types::InterAgentMessage;

/// A channel for sending messages between agents.
#[derive(Debug, Clone)]
pub struct MessageChannel {
    queues: std::collections::HashMap<String, mpsc::UnboundedSender<InterAgentMessage>>,
}

impl MessageChannel {
    pub fn new() -> Self {
        Self {
            queues: std::collections::HashMap::new(),
        }
    }

    /// Ensure a queue exists for the given agent.
    pub fn ensure_queue(&mut self, agent_id: &str) -> mpsc::UnboundedReceiver<InterAgentMessage> {
        let (tx, rx) = mpsc::unbounded_channel();
        self.queues.insert(agent_id.to_string(), tx);
        rx
    }

    /// Send a message to the target agent.
    pub async fn send(&self, msg: InterAgentMessage) {
        if let Some(tx) = self.queues.get(&msg.target_id) {
            let _ = tx.send(msg);
        }
    }

    /// Clean up the queue for a given agent.
    pub fn cleanup(&mut self, agent_id: &str) {
        self.queues.remove(agent_id);
    }
}

impl Default for MessageChannel {
    fn default() -> Self {
        Self::new()
    }
}
