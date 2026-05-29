"""Completion watcher -- background task that notifies parent on subagent completion."""

from __future__ import annotations

from typing import TYPE_CHECKING
from codeflow.agent.subagent.types import InterAgentMessage

if TYPE_CHECKING:
    from codeflow.agent.subagent.channel import MessageChannel
    from codeflow.agent.subagent.registry import AgentRegistry
    from codeflow.agent.subagent.thread import SubAgentThread


class CompletionWatcher:
    def __init__(
        self,
        channel: MessageChannel,
        registry: AgentRegistry,
    ) -> None:
        self._channel = channel
        self._registry = registry

    async def watch(self, thread: SubAgentThread, parent_id: str) -> None:
        try:
            await thread.wait_until_terminal()
        except Exception:
            pass

        msg = InterAgentMessage(
            source_id=thread.task_id,
            target_id=parent_id,
            content=thread.build_bridge_summary(),
            trigger_turn=True,
        )
        await self._channel.send(msg)