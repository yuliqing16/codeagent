from __future__ import annotations

from codeflow.collaboration import CollaborationMode
from codeflow.tools.base import BaseTool


class EnterPlanModeTool(BaseTool):

    name = "EnterPlanMode"
    description = (
        "Switch to Plan mode where only read-only tools are available "
        "(Read, LS, Glob, Grep, WebFetch, WebSearch, TodoWrite). "
        "Use when you need to explore and plan before making changes. "
        "Mode change takes effect on the next turn."
    )
    parameters = {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": False,
    }

    def __init__(self, agent) -> None:
        self._agent = agent

    async def execute(self, **kwargs) -> str:
        self._agent.set_collaboration_mode(CollaborationMode.PLAN)
        return (
            "Switched to Plan mode. Only read-only tools are now available. "
            "Use ExitPlanMode when you have a plan ready."
        )


class ExitPlanModeTool(BaseTool):

    name = "ExitPlanMode"
    description = (
        "Exit Plan mode and return to Build mode with full tool access. "
        "You must provide the plan content. "
        "The plan is recorded in context for reference during implementation."
    )
    parameters = {
        "type": "object",
        "properties": {
            "plan": {
                "type": "string",
                "description": "The plan content to submit",
            },
        },
        "required": ["plan"],
        "additionalProperties": False,
    }

    def __init__(self, agent) -> None:
        self._agent = agent

    async def execute(self, plan: str, **kwargs) -> str:
        self._agent.set_collaboration_mode(CollaborationMode.BUILD)
        try:
            self._agent.context.add_system_overlay(
                f"Plan (approved):\n{plan}", tag="plan:exit"
            )
        except Exception:
            pass
        return (
            "Switched to Build mode. Plan has been recorded. "
            "Full tool access is now available."
        )
