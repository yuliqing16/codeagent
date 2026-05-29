"""Async message queues for inter-agent communication."""

from __future__ import annotations

import asyncio
from codeflow.agent.subagent.types import InterAgentMessage


class MessageChannel:
    def __init__(self) -> None:
        self._queues: dict[str, asyncio.Queue[InterAgentMessage]] = {}

    def ensure_queue(self, agent_id: str) -> None:
        if agent_id not in self._queues:
            self._queues[agent_id] = asyncio.Queue()

    async def send(self, msg: InterAgentMessage) -> None:
        queue = self._queues.get(msg.target_id)
        if queue is None:
            return
        await queue.put(msg)

    async def receive(self, agent_id: str) -> InterAgentMessage | None:
        queue = self._queues.get(agent_id)
        if queue is None or queue.empty():
            return None
        try:
            return queue.get_nowait()
        except asyncio.QueueEmpty:
            return None

    async def drain(self, agent_id: str) -> list[InterAgentMessage]:
        messages: list[InterAgentMessage] = []
        queue = self._queues.get(agent_id)
        if queue is None:
            return messages
        while not queue.empty():
            try:
                messages.append(queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        return messages

    def cleanup(self, agent_id: str) -> None:
        self._queues.pop(agent_id, None)