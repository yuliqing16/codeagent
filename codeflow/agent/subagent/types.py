"""Core data types for the subagent system."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum


class AgentStatus(Enum):
    PENDING = "pending"
    INITIALIZING = "initializing"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    ERRORED = "errored"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


@dataclass
class AgentRoleConfig:
    name: str
    description: str
    instructions: str
    model: str | None = None
    tools: list[str] | None = None
    allow_writes: bool = False
    max_turns: int = 3
    timeout: float = 300.0
    fork_turns: int | None = None
    nickname: str | None = None


@dataclass
class SubAgentTaskHandle:
    task_id: str
    path: str
    status: AgentStatus
    event: asyncio.Event


@dataclass
class SubAgentResult:
    task_id: str
    content: str
    success: bool
    error: str | None = None
    tool_calls_count: int = 0
    turns_used: int = 0
    files_read: list[str] = field(default_factory=list)
    files_changed: list[str] = field(default_factory=list)


@dataclass
class SubAgentEvent:
    task_id: str
    event_type: str
    data: dict = field(default_factory=dict)
    description: str = ""
    subagent_type: str = ""


@dataclass
class InterAgentMessage:
    source_id: str
    target_id: str
    content: str
    trigger_turn: bool = False