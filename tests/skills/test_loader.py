import pytest
import tempfile
from pathlib import Path
from codeflow.skills.base import Skill, SkillConfig, load_skill_from_markdown
from codeflow.skills.loader import SkillLoader


def test_skill_config():
    config = SkillConfig(
        name="test-skill",
        description="A test skill",
        trigger_type="keyword",
        trigger_keywords=["test"]
    )
    skill = Skill(config=config, prompt="Test prompt", path=Path("/tmp"))
    
    assert skill.name == "test-skill"
    assert skill.matches_trigger("this is a test")
    assert not skill.matches_trigger("no match here")


def test_load_skill_from_markdown():
    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "my-skill"
        skill_dir.mkdir()
        
        (skill_dir / "SKILL.md").write_text("""---
name: my-skill
description: My skill
trigger:
  type: keyword
  keywords: ["test"]
---
My skill prompt with {input}
""")
        
        skill = load_skill_from_markdown(skill_dir / "SKILL.md")
        
        assert skill is not None
        assert skill.name == "my-skill"
        assert skill.description == "My skill"
        assert skill.prompt == "My skill prompt with {input}"
        assert skill.config.trigger_type == "keyword"
        assert skill.config.trigger_keywords == ["test"]
        assert skill.matches_trigger("this is a test")
        assert not skill.matches_trigger("no match here")


def test_skill_loader_discovers_skill_md():
    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "my-skill"
        skill_dir.mkdir()
        
        (skill_dir / "SKILL.md").write_text("""---
name: my-skill
description: My markdown skill
---
Markdown skill content
""")
        
        loader = SkillLoader()
        loader.add_search_path(Path(tmpdir))
        skills = loader.load_all()
        
        assert "my-skill" in skills


def test_skill_loader_search_paths():
    """Verify default search paths include standard directories"""
    loader = SkillLoader()
    paths = [str(p) for p in loader.search_paths]
    assert any(".codeflow/skills" in p for p in paths)
    assert any(".agent/skills" in p for p in paths)
