from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from codeflow.collaboration import CollaborationMode
from codeflow.tools.plan_mode import EnterPlanModeTool, ExitPlanModeTool


@pytest.mark.asyncio
async def test_enter_plan_mode():
    agent = MagicMock()
    agent._pending_mode = None
    agent.set_collaboration_mode = MagicMock()
    tool = EnterPlanModeTool(agent)
    result = await tool.execute()
    assert "plan mode" in result.lower()
    agent.set_collaboration_mode.assert_called_once_with(CollaborationMode.PLAN)


@pytest.mark.asyncio
async def test_exit_plan_mode():
    agent = MagicMock()
    agent._pending_mode = None
    agent.set_collaboration_mode = MagicMock()
    agent.context = MagicMock()
    tool = ExitPlanModeTool(agent)
    result = await tool.execute(plan="Step 1: analyze\nStep 2: implement")
    assert "build mode" in result.lower()
    agent.set_collaboration_mode.assert_called_once_with(CollaborationMode.BUILD)


@pytest.mark.asyncio
async def test_exit_plan_mode_context_overlay():
    agent = MagicMock()
    agent._pending_mode = None
    agent.set_collaboration_mode = MagicMock()
    agent.context = MagicMock()
    tool = ExitPlanModeTool(agent)
    await tool.execute(plan="my plan")
    agent.context.add_system_overlay.assert_called_once_with(
        "Plan (approved):\nmy plan", tag="plan:exit"
    )


@pytest.mark.asyncio
async def test_exit_plan_mode_context_overlay_graceful():
    agent = MagicMock()
    agent._pending_mode = None
    agent.set_collaboration_mode = MagicMock()
    agent.context = MagicMock()
    agent.context.add_system_overlay.side_effect = AttributeError("nope")
    tool = ExitPlanModeTool(agent)
    result = await tool.execute(plan="my plan")
    assert "build mode" in result.lower()
    agent.set_collaboration_mode.assert_called_once_with(CollaborationMode.BUILD)


def test_enter_plan_mode_spec():
    agent = MagicMock()
    tool = EnterPlanModeTool(agent)
    spec = tool.to_openai_spec()
    assert spec["function"]["name"] == "EnterPlanMode"


def test_exit_plan_mode_spec():
    agent = MagicMock()
    tool = ExitPlanModeTool(agent)
    spec = tool.to_openai_spec()
    assert spec["function"]["name"] == "ExitPlanMode"
    assert "plan" in spec["function"]["parameters"]["required"]
