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
    prompt_file: str = "prompt.md"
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
        """Render the prompt template with context"""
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


def load_skill_from_yaml(yaml_path: Path) -> Optional[Skill]:
    """Load a skill from its skill.yaml file"""
    import yaml
    
    if not yaml_path.exists():
        return None
    
    try:
        with open(yaml_path) as f:
            data = yaml.safe_load(f)
        
        trigger_data = data.get("trigger")
        if not isinstance(trigger_data, dict):
            trigger_data = {}
        config = SkillConfig(
            name=data.get("name", yaml_path.parent.name),
            description=data.get("description", ""),
            version=data.get("version", "1.0.0"),
            author=data.get("author", ""),
            trigger_type=trigger_data.get("type", "manual"),
            trigger_keywords=trigger_data.get("keywords", []),
            prompt_file=data.get("prompt_file", "prompt.md"),
            allowed_tools=data.get("allowed_tools", []),
            as_subagent=data.get("as_subagent", False),
            max_turns=data.get("max_turns", 10),
            timeout=data.get("timeout", 300),
        )
        
        prompt_path = yaml_path.parent / config.prompt_file
        prompt = prompt_path.read_text() if prompt_path.exists() else ""
        
        return Skill(config=config, prompt=prompt, path=yaml_path.parent)
    
    except Exception as e:
        from codeflow import debug
        debug.log_error(e, f"Error loading skill from {yaml_path}")
        return None
