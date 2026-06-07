//! Agent status transition rules.

use super::types::AgentStatus;

/// Valid transitions from each status.
const TRANSITIONS: &[(AgentStatus, &[AgentStatus])] = &[
    (AgentStatus::Pending, &[AgentStatus::Initializing]),
    (AgentStatus::Initializing, &[AgentStatus::Running, AgentStatus::Errored]),
    (AgentStatus::Running, &[AgentStatus::Completed, AgentStatus::Errored, AgentStatus::Cancelled, AgentStatus::TimedOut, AgentStatus::Waiting]),
    (AgentStatus::Waiting, &[AgentStatus::Running, AgentStatus::Completed, AgentStatus::Errored]),
];

/// Terminal statuses that cannot transition further.
const TERMINAL: &[AgentStatus] = &[
    AgentStatus::Completed,
    AgentStatus::Errored,
    AgentStatus::Cancelled,
    AgentStatus::TimedOut,
];

/// Returns true if the status is terminal (no further transitions).
pub fn is_terminal(status: AgentStatus) -> bool {
    TERMINAL.contains(&status)
}

/// Validates that a transition from `current` to `next` is allowed.
pub fn validate_transition(current: AgentStatus, next: AgentStatus) -> bool {
    if is_terminal(current) {
        return false;
    }
    TRANSITIONS
        .iter()
        .find(|(s, _)| *s == current)
        .map(|(_, allowed)| allowed.contains(&next))
        .unwrap_or(false)
}
