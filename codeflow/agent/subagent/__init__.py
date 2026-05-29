"""Codex-style multi-agent subagent system."""

from codeflow.agent.subagent.types import (
    AgentStatus,
    AgentRoleConfig,
    SubAgentTaskHandle,
    SubAgentResult,
    SubAgentEvent,
    InterAgentMessage,
)
from codeflow.agent.subagent.lifecycle import (
    is_terminal,
    validate_transition,
)
from codeflow.agent.subagent.spawn_tree import SpawnTree
from codeflow.agent.subagent.context import ForkContext
from codeflow.agent.subagent.channel import MessageChannel
from codeflow.agent.subagent.watcher import CompletionWatcher

__all__ = [
    "AgentStatus",
    "AgentRoleConfig",
    "SubAgentTaskHandle",
    "SubAgentResult",
    "SubAgentEvent",
    "InterAgentMessage",
    "is_terminal",
    "validate_transition",
    "SpawnTree",
    "ForkContext",
    "MessageChannel",
    "CompletionWatcher",
    "AgentRoleLoader",
    "AgentRegistry",
    "SubAgentThread",
    "SubAgentSystem",
    "SUBAGENT_TOOL_SCHEMAS",
]


def __getattr__(name):
    if name == "AgentRoleLoader":
        from codeflow.agent.subagent.role import AgentRoleLoader
        return AgentRoleLoader
    if name == "AgentRegistry":
        from codeflow.agent.subagent.registry import AgentRegistry
        return AgentRegistry
    if name == "SubAgentThread":
        from codeflow.agent.subagent.thread import SubAgentThread
        return SubAgentThread
    if name == "SubAgentSystem":
        from codeflow.agent.subagent.manager import SubAgentSystem
        return SubAgentSystem
    if name == "SUBAGENT_TOOL_SCHEMAS":
        from codeflow.agent.subagent.tools import SUBAGENT_TOOL_SCHEMAS
        return SUBAGENT_TOOL_SCHEMAS
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")