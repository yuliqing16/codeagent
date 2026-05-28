"""Tests for the shared slash command service."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from codeflow.commands.base import (
    BaseCommand,
    CommandAction,
    CommandContext,
    CommandResult,
    CommandSpec,
)
from codeflow.commands.registry import CommandRegistry
from codeflow.commands.service import CommandService


class EchoCommand(BaseCommand):
    name = "echo"
    description = "Echo arguments"
    aliases = ("say",)
    category = "Testing"
    usage = "/echo [text]"
    argument_hint = "[text]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(
            success=True,
            message=" ".join(ctx.args),
            actions=[
                CommandAction(
                    type="append_message",
                    payload={"role": "system", "content": "rendered"},
                )
            ],
        )


def test_command_spec_is_derived_from_legacy_command_fields():
    spec = EchoCommand().spec

    assert spec == CommandSpec(
        name="echo",
        description="Echo arguments",
        aliases=("say",),
        category="Testing",
        usage="/echo [text]",
        argument_hint="[text]",
        source="builtin",
    )


def test_registry_parses_quoted_arguments_with_shlex():
    registry = CommandRegistry()

    name, args = registry.parse('/echo "hello world" --flag=value')

    assert name == "echo"
    assert args == ["hello world", "--flag=value"]


def test_registry_resolves_aliases_and_formats_metadata():
    registry = CommandRegistry()
    command = EchoCommand()
    registry.register(command)

    assert registry.get("echo") is command
    assert registry.get("say") is command
    assert registry.resolve_name("say") == "echo"

    formatted = registry.format_command_list()
    assert "/echo" in formatted
    assert "(say)" in formatted
    assert "[Testing]" in formatted
    assert "[text]" in formatted


@pytest.mark.asyncio
async def test_command_service_executes_alias_with_structured_actions():
    registry = CommandRegistry()
    registry.register(EchoCommand())
    app = MagicMock()
    app.command_registry = registry

    execution = await CommandService(registry).execute("/say 'hello world'", app)

    assert execution.handled is True
    assert execution.command_name == "echo"
    assert execution.input_name == "say"
    assert execution.result is not None
    assert execution.result.message == "hello world"
    assert execution.result.actions[0].type == "append_message"


@pytest.mark.asyncio
async def test_command_service_reports_unknown_with_suggestions():
    registry = CommandRegistry()
    registry.register(EchoCommand())
    app = MagicMock()
    app.command_registry = registry

    execution = await CommandService(registry).execute("/ecoh", app)

    assert execution.handled is True
    assert execution.result is not None
    assert execution.result.success is False
    assert "Unknown command" in execution.result.message
    assert "/echo" in execution.result.message


class ModelCommand(BaseCommand):
    name = "model"
    description = "Select model"
    aliases = ("models",)
    category = "Model"
    usage = "/model [id]"
    argument_hint = "[id]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(success=True, message="Model selected")


@pytest.mark.asyncio
async def test_command_service_auto_resolves_unique_partial_match():
    """When a partial name matches exactly one command, auto-resolve and execute it."""
    registry = CommandRegistry()
    registry.register(EchoCommand())
    registry.register(ModelCommand())
    app = MagicMock()

    # "mod" only matches "model", not "echo"
    execution = await CommandService(registry).execute("/mod", app)

    assert execution.handled is True
    assert execution.command_name == "model"
    assert execution.input_name == "mod"
    assert execution.result is not None
    assert execution.result.success is True
    assert execution.result.message == "Model selected"


@pytest.mark.asyncio
async def test_command_service_auto_resolve_preserves_args():
    """Auto-resolved commands still receive their original arguments."""
    registry = CommandRegistry()
    registry.register(EchoCommand())
    app = MagicMock()

    # "ec" matches only "echo"
    execution = await CommandService(registry).execute("/ec hello world", app)

    assert execution.handled is True
    assert execution.command_name == "echo"
    assert execution.input_name == "ec"
    assert execution.result is not None
    assert execution.result.message == "hello world"


@pytest.mark.asyncio
async def test_command_service_ambiguous_partial_returns_suggestions():
    """When multiple commands match a partial name, return suggestions instead of executing."""
    registry = CommandRegistry()
    registry.register(EchoCommand())
    registry.register(ModelCommand())
    app = MagicMock()

    # Both "echo" and "model" could be intended — but "m" matches only "model"
    # Use a prefix that genuinely matches both, e.g. "e" doesn't match "model"
    # Actually we need two commands sharing a prefix. Let's use "mo" which
    # would match "model" only in this registry — so we need a "monitor" too.
    from codeflow.commands.base import BaseCommand as BC

    class MonitorCommand(BC):
        name = "monitor"
        description = "Monitor tasks"

        async def execute(self, ctx: CommandContext) -> CommandResult:
            return CommandResult(success=True, message="monitoring")

    registry.register(MonitorCommand())

    # "mo" matches both "model" and "monitor" — ambiguous
    execution = await CommandService(registry).execute("/mo", app)

    assert execution.handled is True
    assert execution.result is not None
    assert execution.result.success is False
    assert "Unknown command" in execution.result.message
    assert "/model" in execution.result.message or "/monitor" in execution.result.message


@pytest.mark.asyncio
async def test_command_service_continues_pending_command():
    command = EchoCommand()
    app = MagicMock()

    command.execute = AsyncMock(return_value=CommandResult(success=True, message="continued"))

    result = await CommandService(CommandRegistry()).continue_command(
        command,
        app,
        "plain continuation",
    )

    assert result.message == "continued"
    command.execute.assert_awaited_once()
    ctx = command.execute.await_args.args[0]
    assert ctx.raw_input == "plain continuation"
    assert ctx.args == []
