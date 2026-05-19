"""Skill loader and registry"""

from pathlib import Path
from typing import Optional
from codeflow.config.paths import get_global_config_dir, get_project_config_dir
from codeflow.skills.base import Skill, load_skill_from_markdown


class SkillLoader:
    """Loads and manages skills from directories"""
    
    def __init__(self):
        self.skills: dict[str, Skill] = {}
        self.search_paths: list[Path] = []
        self._init_search_paths()
    
    def _init_search_paths(self):
        """Initialize skill search paths"""
        # Global skills: ~/.codeflow/skills/
        global_dir = get_global_config_dir() / "skills"
        if global_dir not in self.search_paths:
            self.search_paths.append(global_dir)
        
        # Global skills: ~/.agent/skills/
        agent_dir = Path.home() / ".agent" / "skills"
        if agent_dir not in self.search_paths:
            self.search_paths.append(agent_dir)
        
        # Project skills: ./.codeflow/skills/
        project_dir = get_project_config_dir() / "skills"
        if project_dir not in self.search_paths:
            self.search_paths.append(project_dir)
    
    def add_search_path(self, path: Path):
        """Add a custom search path"""
        if path not in self.search_paths:
            self.search_paths.append(path)
    
    def load_all(self) -> dict[str, Skill]:
        """Load all skills from search paths"""
        for search_path in self.search_paths:
            if search_path.exists():
                self._load_from_directory(search_path)
        return self.skills
    
    def _load_from_directory(self, directory: Path):
        """Load all skills from a directory"""
        for skill_dir in directory.iterdir():
            if skill_dir.is_dir():
                md_path = skill_dir / "SKILL.md"
                if md_path.exists():
                    skill = load_skill_from_markdown(md_path)
                    if skill:
                        self.skills[skill.name] = skill
    
    def get(self, name: str) -> Optional[Skill]:
        """Get a skill by name"""
        return self.skills.get(name)
    
    def list_names(self) -> list[str]:
        """List all loaded skill names"""
        return list(self.skills.keys())
    
    def find_matching_skill(self, text: str) -> Optional[Skill]:
        """Find a skill that matches the trigger text"""
        for skill in self.skills.values():
            if skill.matches_trigger(text):
                return skill
        return None
    
    def reload(self):
        """Reload all skills"""
        self.skills.clear()
        self.load_all()
