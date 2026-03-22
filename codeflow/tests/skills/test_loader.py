import pytest
import tempfile
from pathlib import Path
from codeflow.skills.base import Skill, SkillConfig, load_skill_from_yaml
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


def test_load_skill_from_yaml():
    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "test-skill"
        skill_dir.mkdir()
        
        (skill_dir / "skill.yaml").write_text("""
name: test-skill
description: Test skill
trigger:
  type: keyword
  keywords:
    - "test"
""")
        (skill_dir / "prompt.md").write_text("Test prompt: {input}")
        
        skill = load_skill_from_yaml(skill_dir / "skill.yaml")
        
        assert skill is not None
        assert skill.name == "test-skill"
        assert skill.prompt == "Test prompt: {input}"


def test_skill_loader():
    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "my-skill"
        skill_dir.mkdir()
        
        (skill_dir / "skill.yaml").write_text("""
name: my-skill
description: My skill
""")
        (skill_dir / "prompt.md").write_text("My prompt")
        
        loader = SkillLoader()
        loader.add_search_path(Path(tmpdir))
        skills = loader.load_all()
        
        assert "my-skill" in skills
