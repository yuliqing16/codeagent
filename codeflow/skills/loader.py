"""Skill loader and registry"""

from pathlib import Path
from typing import Optional
from codeflow.config.paths import get_skills_dir
from codeflow.skills.base import Skill, load_skill_from_yaml


# Builtin skills directory (relative to this file)
_BUILTIN_SKILLS_DIR = Path(__file__).parent / "builtin"


class SkillLoader:
    """Loads and manages skills from directories"""
    
    def __init__(self):
        self.skills: dict[str, Skill] = {}
        self.search_paths: list[Path] = []
        self._init_search_paths()
    
    def _init_search_paths(self):
        """Initialize skill search paths"""
        # Builtin skills: package internal skills
        if _BUILTIN_SKILLS_DIR.exists() and _BUILTIN_SKILLS_DIR not in self.search_paths:
            self.search_paths.append(_BUILTIN_SKILLS_DIR)
        
        # Global skills: ~/.codeflow/skills/
        global_dir = get_skills_dir(global_scope=True)
        if global_dir not in self.search_paths:
            self.search_paths.append(global_dir)
        
        # Project skills: ./.codeflow/skills/
        project_dir = get_skills_dir(global_scope=False)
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
                yaml_path = skill_dir / "skill.yaml"
                if yaml_path.exists():
                    skill = load_skill_from_yaml(yaml_path)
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
