"""Skill base class"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class SkillConfig:
    """Configuration for a skill"""
    name: str
    description: str
    version: str = "1.0.0"
    author: str = ""
    trigger_type: str = "manual"  # manual | keyword | auto
    trigger_keywords: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    as_subagent: bool = False
    max_turns: int = 10
    timeout: int = 300


@dataclass
class Skill:
    """A loaded skill"""
    config: SkillConfig
    prompt: str
    path: Path
    
    @property
    def name(self) -> str:
        return self.config.name
    
    @property
    def description(self) -> str:
        return self.config.description
    
    def get_system_prompt(self, **context) -> str:
        """Render the prompt template with context.
        
        Automatically injects ``skill_path`` (absolute path of the skill
        directory) so that prompts can reference scripts and resources
        co-located with the skill.
        """
        # Always provide skill_path so prompts can reference skill-local files
        if "skill_path" not in context:
            context["skill_path"] = str(self.path.resolve())
        try:
            return self.prompt.format(**context)
        except KeyError:
            return self.prompt
    
    def matches_trigger(self, text: str) -> bool:
        if self.config.trigger_type == "manual":
            return False
        if self.config.trigger_type == "auto":
            return True
        if self.config.trigger_type == "keyword":
            text_lower = text.lower()
            return any(kw.lower() in text_lower for kw in self.config.trigger_keywords)
        return False


def load_skill_from_markdown(md_path: Path) -> Optional[Skill]:
    """Load a skill from a SKILL.md file with YAML frontmatter.
    
    Expected format:
    ---
    name: skill-name
    description: What it does
    trigger:
      type: keyword
      keywords: [kw1, kw2]
    ---
    
    Skill prompt content goes here...
    """
    import yaml
    
    if not md_path.exists():
        return None
    
    try:
        content = md_path.read_text()
        
        if not content.startswith("---"):
            return None
        
        parts = content.split("---", 2)
        if len(parts) < 3:
            return None
        
        frontmatter = yaml.safe_load(parts[1])
        if not isinstance(frontmatter, dict):
            return None
        
        prompt = parts[2].strip()
        
        trigger_data = frontmatter.get("trigger")
        if not isinstance(trigger_data, dict):
            trigger_data = {}
        
        config = SkillConfig(
            name=frontmatter.get("name", md_path.parent.name),
            description=frontmatter.get("description", ""),
            version=frontmatter.get("version", "1.0.0"),
            author=frontmatter.get("author", ""),
            trigger_type=trigger_data.get("type", "manual"),
            trigger_keywords=trigger_data.get("keywords", []),
            allowed_tools=frontmatter.get("allowed_tools", []),
            as_subagent=frontmatter.get("as_subagent", False),
            max_turns=frontmatter.get("max_turns", 10),
            timeout=frontmatter.get("timeout", 300),
        )
        
        return Skill(config=config, prompt=prompt, path=md_path.parent)
    
    except Exception as e:
        from codeflow import debug
        debug.log_error(e, f"Error loading skill from {md_path}")
        return None
