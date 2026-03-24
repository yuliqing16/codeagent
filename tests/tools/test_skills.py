import pytest
from unittest.mock import AsyncMock, MagicMock
from codeflow.tools.skills import ActivateSkillTool, SkillTool
from codeflow.agent.core import Agent


@pytest.mark.asyncio
async def test_activate_skill_tool():
    # Setup mock agent
    agent = MagicMock()
    agent.execute_skill = AsyncMock(return_value="skill result")
    
    tool = ActivateSkillTool(agent)
    assert tool.name == "activate_skill"
    
    result = await tool.execute(name="brainstorming", input="test task")
    
    agent.execute_skill.assert_called_once_with("brainstorming", "test task")
    assert result == "skill result"


@pytest.mark.asyncio
async def test_skill_tool_alias():
    # Setup mock agent
    agent = MagicMock()
    agent.execute_skill = AsyncMock(return_value="skill result")
    
    tool = SkillTool(agent)
    assert tool.name == "Skill"
    
    result = await tool.execute(name="tdd", input="fix bug")
    
    agent.execute_skill.assert_called_once_with("tdd", "fix bug")
    assert result == "skill result"
