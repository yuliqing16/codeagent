"""Tool for activating skills"""

from typing import Any
from codeflow.tools.base import BaseTool


class ActivateSkillTool(BaseTool):
    """Tool to activate a specific skill"""
    
    name = "activate_skill"
    description = "Activates a specialized agent skill by name. Use this when you identify a task that matches a skill's description. It provides specialized guidance, instructions, or can even spawn a subagent to handle the task."
    
    parameters = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "The name of the skill to activate (e.g., 'brainstorming', 'test-driven-development', 'systematic-debugging')"
            },
            "input": {
                "type": "string",
                "description": "Optional: The task or context to pass to the skill"
            }
        },
        "required": ["name"],
        "additionalProperties": False
    }
    
    def __init__(self, agent):
        self.agent = agent
    
    async def execute(self, name: str, input: str = "") -> str:
        """Execute skill activation"""
        return await self.agent.execute_skill(name, input)


class SkillTool(ActivateSkillTool):
    """Alias for activate_skill tool as 'Skill'"""
    name = "Skill"
    description = "Activates a specialized agent skill by name. This is an alias for activate_skill."
