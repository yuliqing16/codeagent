"""AgentRegistry — global registration, slot management, depth/thread limits."""

from __future__ import annotations

import asyncio
import uuid
from typing import TYPE_CHECKING
from codeflow.agent.subagent.types import AgentStatus, SubAgentTaskHandle
from codeflow.agent.subagent.spawn_tree import SpawnTree

if TYPE_CHECKING:
    from codeflow.agent.subagent.thread import SubAgentThread


class AgentRegistry:
    def __init__(self, max_threads: int = 6, max_depth: int = 1) -> None:
        self.max_threads = max_threads
        self.max_depth = max_depth
        self._slots: dict[str, SubAgentThread | None] = {}
        self._semaphore = asyncio.Semaphore(max_threads)
        self._completed: dict[str, asyncio.Event] = {}
        self._tree = SpawnTree()

    async def reserve(self, parent_id: str | None, agent_type: str) -> str:
        if parent_id is not None:
            depth = self._tree.depth(parent_id) + 1
            if depth > self.max_depth:
                raise RuntimeError("Agent depth limit reached. Solve the task yourself.")

        if len(self._slots) >= self.max_threads:
            raise RuntimeError("Max concurrent agents reached.")

        await self._semaphore.acquire()

        task_id = uuid.uuid4().hex[:8]
        self._slots[task_id] = None
        self._completed[task_id] = asyncio.Event()
        self._tree.add_edge(parent_id, task_id)
        return task_id

    async def register(self, task_id: str, thread: SubAgentThread) -> None:
        self._slots[task_id] = thread

    async def unregister(self, task_id: str) -> None:
        if task_id not in self._slots and task_id not in self._completed:
            return
        had_slot = task_id in self._slots
        self._completed.get(task_id, asyncio.Event()).set()

        for child_id in self._tree.children_of(task_id):
            await self.unregister(child_id)

        self._slots.pop(task_id, None)
        self._completed.pop(task_id, None)
        self._tree.remove_node(task_id)

        if had_slot:
            try:
                self._semaphore.release()
            except ValueError:
                pass

    async def cancel_subtree(self, task_id: str) -> None:
        for child_id in list(self._tree.children_of(task_id)):
            await self.cancel_subtree(child_id)

        thread = self._slots.get(task_id)
        if thread is not None:
            thread.cancel()

        await self.unregister(task_id)

    async def wait_completion(self, task_id: str, timeout: float) -> AgentStatus:
        event = self._completed.get(task_id)
        if event is None:
            return AgentStatus.COMPLETED
        try:
            await asyncio.wait_for(event.wait(), timeout=timeout)
            thread = self._slots.get(task_id)
            if thread is not None:
                return thread.status
            return AgentStatus.COMPLETED
        except asyncio.TimeoutError:
            thread = self._slots.get(task_id)
            if thread is not None:
                return thread.status
            return AgentStatus.PENDING

    def get_handle(self, task_id: str) -> SubAgentTaskHandle:
        thread = self._slots.get(task_id)
        status = thread.status if thread is not None else AgentStatus.PENDING
        return SubAgentTaskHandle(
            task_id=task_id,
            path=self._build_path(task_id),
            status=status,
            event=self._completed.get(task_id, asyncio.Event()),
        )

    def list_active(self) -> list[SubAgentTaskHandle]:
        return [self.get_handle(tid) for tid in self._slots]

    def _build_path(self, task_id: str) -> str:
        parts = [task_id]
        current = task_id
        while True:
            parent = self._tree.parent_of(current)
            if parent is None:
                break
            parts.append(parent)
            current = parent
        return "/".join(reversed(parts))
