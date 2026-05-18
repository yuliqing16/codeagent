"""Tool for activating skills"""

from typing import Any, Optional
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
            "input_text": {
                "type": "string",
                "description": "Optional: The task or context to pass to the skill"
            }
        },
        "required": ["name"],
        "additionalProperties": False
    }

    def __init__(self, agent):
        self.agent = agent

    async def execute(self, name: str, input_text: str = "") -> str:
        """Execute skill activation"""
        from codeflow import debug

        skill = self.agent.skills.get(name)
        if not skill:
            return f"Error: Skill '{name}' not found"

        desc = skill.description or ""
        activation_msg = f"✅ **Skill Activated**: `{name}`\n\n> {desc}\n\n"

        try:
            result = await self.agent.execute_skill(name, input_text)
        except Exception as e:
            debug.log_error(e, f"Error executing skill {name}")
            return f"Error executing skill '{name}': {str(e)}"

        if result == "Skill prompt injected into context":
            return activation_msg + "Specialized instructions have been added to the system context."

        return activation_msg + result


class SkillTool(ActivateSkillTool):
    """Progressively disclose skill guidance, then activate on request."""

    name = "Skill"
    description = "Inspect or activate a specialized agent skill. Call without action first to read a short summary; call with action='activate' only when the skill is needed for the current task."
    parameters = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "The name of the skill to inspect or activate"
            },
            "input_text": {
                "type": "string",
                "description": "Optional: The task or context to pass when activating the skill"
            },
            "action": {
                "type": "string",
                "enum": ["describe", "activate"],
                "description": "Use 'describe' first for progressive disclosure; use 'activate' to load or run the skill"
            }
        },
        "required": ["name"],
        "additionalProperties": False
    }

    async def execute(self, name: str, input_text: str = "", action: str = "describe") -> str:
        if action == "activate":
            return await super().execute(name=name, input_text=input_text)

        skill = self.agent.skills.get(name)
        if not skill:
            return f"Error: Skill '{name}' not found"

        return (
            f"Skill available: `{name}`\n\n"
            f"> {skill.description or 'No description available.'}\n\n"
            "To use this skill for the current task, call Skill again with action='activate'."
        )
