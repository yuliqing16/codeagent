"""Agent status transition rules."""

from codeflow.agent.subagent.types import AgentStatus

_TRANSITIONS: dict[AgentStatus, set[AgentStatus]] = {
    AgentStatus.PENDING: {AgentStatus.INITIALIZING},
    AgentStatus.INITIALIZING: {AgentStatus.RUNNING, AgentStatus.ERRORED},
    AgentStatus.RUNNING: {
        AgentStatus.COMPLETED,
        AgentStatus.ERRORED,
        AgentStatus.CANCELLED,
        AgentStatus.TIMED_OUT,
        AgentStatus.WAITING,
    },
    AgentStatus.WAITING: {AgentStatus.RUNNING, AgentStatus.COMPLETED, AgentStatus.ERRORED},
}

_TERMINAL = frozenset({
    AgentStatus.COMPLETED,
    AgentStatus.ERRORED,
    AgentStatus.CANCELLED,
    AgentStatus.TIMED_OUT,
})


def is_terminal(status: AgentStatus) -> bool:
    return status in _TERMINAL


def validate_transition(current: AgentStatus, next_status: AgentStatus) -> bool:
    if is_terminal(current):
        return False
    return next_status in _TRANSITIONS.get(current, set())