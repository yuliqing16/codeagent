"""Fork context helpers -- extract parent messages for subagent context."""

from __future__ import annotations

import copy
from codeflow.agent.context import Message


class ForkContext:
    @staticmethod
    def from_parent_messages(
        messages: list[Message],
        fork_turns: int | None = None,
    ) -> list[Message]:
        if fork_turns is None:
            return []

        filtered = []
        for msg in messages:
            if msg.role == "tool":
                continue
            if msg.role == "assistant" and msg.tool_calls:
                continue

            cloned = copy.copy(msg)
            cloned.reasoning_content = None
            filtered.append(cloned)

        if fork_turns == 0:
            return filtered

        turns: list[list[Message]] = []
        current_turn: list[Message] = []
        for msg in filtered:
            if msg.role == "user" and current_turn:
                turns.append(current_turn)
                current_turn = []
            current_turn.append(msg)
        if current_turn:
            turns.append(current_turn)

        result = []
        for turn in turns[-fork_turns:]:
            result.extend(turn)
        return result