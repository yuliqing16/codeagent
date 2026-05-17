import pytest
from unittest.mock import AsyncMock, MagicMock
from codeflow.tools.skills import ActivateSkillTool, SkillTool
from codeflow.agent.core import Agent


@pytest.mark.asyncio
async def test_activate_skill_tool():
    # Setup mock agent
    agent = MagicMock()
    agent.execute_skill = AsyncMock(return_value="skill result")
    # Setup mock skill with description
    mock_skill = MagicMock()
    mock_skill.description = "Test skill description"
    agent.skills.get = MagicMock(return_value=mock_skill)
    
    tool = ActivateSkillTool(agent)
    assert tool.name == "activate_skill"
    
    result = await tool.execute(name="brainstorming", input_text="test task")

    agent.execute_skill.assert_called_once_with("brainstorming", "test task")
    # Result should include activation message prefix
    assert "✅ **Skill Activated**:" in result
    assert "brainstorming" in result
    assert "skill result" in result


@pytest.mark.asyncio
async def test_skill_tool_alias():
    # Setup mock agent
    agent = MagicMock()
    agent.execute_skill = AsyncMock(return_value="skill result")
    # Setup mock skill with description
    mock_skill = MagicMock()
    mock_skill.description = "Test skill description"
    agent.skills.get = MagicMock(return_value=mock_skill)
    
    tool = SkillTool(agent)
    assert tool.name == "Skill"
    
    result = await tool.execute(name="tdd", input_text="fix bug")

    agent.execute_skill.assert_called_once_with("tdd", "fix bug")
    # Result should include activation message prefix
    assert "✅ **Skill Activated**:" in result
    assert "tdd" in result
    assert "skill result" in result
