"""Tests for Markdown-backed dynamic slash commands."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from codeflow.commands.dynamic import (
    DynamicCommandLoader,
    MarkdownCommand,
    render_command_template,
)
from codeflow.commands.registry import CommandRegistry
from codeflow.commands.service import CommandService


def test_render_command_template_supports_arguments_and_positional_values(tmp_path: Path):
    target = tmp_path / "target.py"
    target.write_text("print('hello')\n", encoding="utf-8")

    rendered = render_command_template(
        "Review $ARGUMENTS\nFirst=$1\nFile:\n@target.py",
        args=["target.py", "--quick"],
        cwd=tmp_path,
    )

    assert "Review target.py --quick" in rendered
    assert "First=target.py" in rendered
    assert "File: target.py" in rendered
    assert "print('hello')" in rendered


def test_dynamic_loader_reads_project_and_user_markdown_commands(tmp_path: Path):
    project_commands = tmp_path / ".codeflow" / "commands"
    user_commands = tmp_path / "home" / ".codeflow" / "commands"
    project_commands.mkdir(parents=True)
    user_commands.mkdir(parents=True)

    (project_commands / "review.md").write_text(
        """---
description: Review a target
category: Workflow
aliases: [rv]
argument-hint: "[target]"
allowed-tools: [Read, Grep]
---
Review $ARGUMENTS
""",
        encoding="utf-8",
    )
    (user_commands / "note.md").write_text(
        """---
description: Make a note
---
Note $ARGUMENTS
""",
        encoding="utf-8",
    )

    loader = DynamicCommandLoader(
        project_root=tmp_path,
        user_commands_dir=user_commands,
    )
    commands = loader.load_all()

    names = {command.name for command in commands}
    review = next(command for command in commands if command.name == "review")

    assert names == {"review", "note"}
    assert review.description == "Review a target"
    assert review.aliases == ("rv",)
    assert review.category == "Workflow"
    assert review.argument_hint == "[target]"
    assert review.allowed_tools == {"Read", "Grep"}


@pytest.mark.asyncio
async def test_markdown_command_starts_agent_turn_with_rendered_prompt(tmp_path: Path):
    command = MarkdownCommand(
        name="review",
        description="Review code",
        prompt_template="Review $ARGUMENTS",
        cwd=tmp_path,
        allowed_tools={"Read"},
    )
    app = MagicMock()

    result = await command.execute(
        command.build_context(app=app, args=["src/app.py"], raw_input="/review src/app.py")
    )

    assert result.success is True
    assert result.actions[0].type == "start_agent_turn"
    assert result.actions[0].payload["prompt"] == "Review src/app.py"
    assert result.actions[0].payload["allowed_tools"] == ["Read"]


@pytest.mark.asyncio
async def test_markdown_command_can_request_subagent_execution(tmp_path: Path):
    command = MarkdownCommand(
        name="inspect",
        description="Inspect in subagent",
        prompt_template="Inspect $ARGUMENTS",
        cwd=tmp_path,
        as_subagent=True,
    )
    app = MagicMock()

    result = await command.execute(
        command.build_context(app=app, args=["src/app.py"], raw_input="/inspect src/app.py")
    )

    assert result.success is True
    assert result.actions[0].type == "start_agent_turn"
    assert result.actions[0].payload["prompt"] == "Inspect src/app.py"
    assert result.actions[0].payload["subagent"] is True


@pytest.mark.asyncio
async def test_markdown_command_can_request_write_enabled_subagent(tmp_path: Path):
    command = MarkdownCommand(
        name="fix",
        description="Fix in subagent",
        prompt_template="Fix $ARGUMENTS",
        cwd=tmp_path,
        as_subagent=True,
        allow_writes=True,
    )
    app = MagicMock()

    result = await command.execute(
        command.build_context(app=app, args=["bug"], raw_input="/fix bug")
    )

    assert result.success is True
    assert result.actions[0].payload["subagent"] is True
    assert result.actions[0].payload["allow_writes"] is True


@pytest.mark.asyncio
async def test_dynamic_command_can_be_executed_through_registry(tmp_path: Path):
    registry = CommandRegistry()
    registry.register(
        MarkdownCommand(
            name="fix",
            description="Fix issue",
            prompt_template="Fix $ARGUMENTS",
            cwd=tmp_path,
        )
    )
    app = MagicMock()
    app.command_registry = registry

    execution = await CommandService(registry).execute("/fix failing test", app)

    assert execution.result is not None
    assert execution.result.actions[0].type == "start_agent_turn"
    assert execution.result.actions[0].payload["prompt"] == "Fix failing test"
