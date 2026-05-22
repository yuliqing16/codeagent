"""Tests for command registry setup and runtime command discovery."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from codeflow.commands.setup import build_builtin_command_registry
from codeflow.commands.service import CommandService
from codeflow.skills.base import Skill, SkillConfig


def test_setup_registers_aliases_for_core_workflow_commands(tmp_path: Path):
    registry = build_builtin_command_registry(cwd=tmp_path)

    assert registry.get("compact") is registry.get("compress")
    assert registry.get("ps") is registry.get("monitor")
    assert registry.get("stop") is registry.get("monitor")
    assert registry.get("new") is not None
    assert registry.get("resume") is not None
    assert registry.get("review") is not None
    assert registry.get("plan") is not None
    assert registry.get("status") is not None
    assert registry.get("mention") is not None


def test_setup_loads_markdown_commands_from_project(tmp_path: Path):
    commands_dir = tmp_path / ".codeflow" / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "audit.md").write_text(
        """---
description: Audit the repository
aliases: [audit-code]
---
Audit $ARGUMENTS
""",
        encoding="utf-8",
    )

    registry = build_builtin_command_registry(cwd=tmp_path)

    assert registry.get("audit") is not None
    assert registry.get("audit-code") is registry.get("audit")


@pytest.mark.asyncio
async def test_setup_registers_skills_as_first_class_commands(tmp_path: Path):
    skill = Skill(
        config=SkillConfig(
            name="code-review",
            description="Review code changes",
            allowed_tools=["Read"],
        ),
        prompt="Review with skill: {input}",
        path=tmp_path / "skills" / "code-review",
    )
    agent = MagicMock()
    agent.skills.skills = {"code-review": skill}
    agent.execute_skill = AsyncMock(return_value="Skill prompt injected into context")

    registry = build_builtin_command_registry(cwd=tmp_path, agent=agent)
    execution = await CommandService(registry).execute("/code-review src/app.py", MagicMock(agent=agent))

    assert registry.get("code-review") is not None
    assert execution.result is not None
    assert execution.result.success is True
    agent.execute_skill.assert_awaited_once_with("code-review", "src/app.py")
