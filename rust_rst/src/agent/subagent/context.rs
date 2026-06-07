//! Fork context — extract parent messages for subagent context.

use crate::agent::context::Message;

/// Extract messages from the parent conversation to seed a subagent's context.
pub struct ForkContext;

impl ForkContext {
    /// Create a list of messages from the parent conversation.
    ///
    /// If `fork_turns` is `None`, returns an empty list (no fork).
    /// If `fork_turns` is `Some(0)`, returns all filtered messages.
    /// Otherwise, returns the last N turns.
    pub fn from_parent_messages(
        messages: &[Message],
        fork_turns: Option<u64>,
    ) -> Vec<Message> {
        let Some(fork_turns) = fork_turns else {
            return Vec::new();
        };

        // Filter out tool messages and assistant messages with tool_calls
        let filtered: Vec<Message> = messages
            .iter()
            .filter(|msg| {
                if msg.role == "tool" {
                    return false;
                }
                if msg.role == "assistant" && msg.tool_calls.is_some() {
                    return false;
                }
                true
            })
            .map(|msg| Message {
                role: msg.role.clone(),
                content: msg.content.clone(),
                tool_calls: None,
                tool_call_id: None,
                reasoning_content: None, // Strip reasoning
            })
            .collect();

        if fork_turns == 0 {
            return filtered;
        }

        // Split into turns (a turn starts with a user message)
        let mut turns: Vec<Vec<Message>> = Vec::new();
        let mut current_turn: Vec<Message> = Vec::new();
        for msg in filtered {
            if msg.role == "user" && !current_turn.is_empty() {
                turns.push(current_turn);
                current_turn = Vec::new();
            }
            current_turn.push(msg);
        }
        if !current_turn.is_empty() {
            turns.push(current_turn);
        }

        // Take last N turns
        let start = turns.len().saturating_sub(fork_turns as usize);
        turns.into_iter().skip(start).flatten().collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fork_context_none_returns_empty() {
        let messages = vec![Message::user("hello")];
        let result = ForkContext::from_parent_messages(&messages, None);
        assert!(result.is_empty());
    }

    #[test]
    fn fork_context_zero_returns_all_filtered() {
        let messages = vec![
            Message::user("hello"),
            Message::assistant("world"),
            Message::tool_result("call-1", "result"),
        ];
        let result = ForkContext::from_parent_messages(&messages, Some(0));
        assert_eq!(result.len(), 2);
        assert_eq!(result[0].role, "user");
        assert_eq!(result[1].role, "assistant");
    }

    #[test]
    fn fork_context_takes_last_n_turns() {
        let messages = vec![
            Message::user("turn 1"),
            Message::assistant("resp 1"),
            Message::user("turn 2"),
            Message::assistant("resp 2"),
            Message::user("turn 3"),
            Message::assistant("resp 3"),
        ];
        let result = ForkContext::from_parent_messages(&messages, Some(1));
        assert_eq!(result.len(), 2);
        assert_eq!(result[0].content.as_deref(), Some("turn 3"));
    }
}
