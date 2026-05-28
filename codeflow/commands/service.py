"""Shared command execution service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.commands.registry import CommandRegistry


@dataclass
class CommandExecution:
    """Outcome of parsing and optionally executing a slash command."""

    handled: bool
    command_name: str | None = None
    input_name: str | None = None
    args: list[str] | None = None
    result: CommandResult | None = None
    command: BaseCommand | None = None


class CommandService:
    """Parse, resolve, and execute commands through one shared path."""

    def __init__(self, registry: CommandRegistry):
        self.registry = registry

    async def execute(self, text: str, app: Any) -> CommandExecution:
        command_text = text.strip()
        if command_text and not command_text.startswith("/"):
            command_text = f"/{command_text}"

        name, args = self.registry.parse(command_text)
        if name is None:
            return CommandExecution(
                handled=True,
                result=CommandResult(
                    success=True,
                    message="Available commands:\n" + self.registry.format_command_list(),
                ),
                args=[],
            )

        command = self.registry.get(name)
        if command is None:
            # Auto-resolve when the partial name matches exactly one command
            matches = self.registry.fuzzy_match(name)
            if len(matches) == 1:
                command = matches[0]
                # Retain the user's original input_name for traceability
            else:
                return CommandExecution(
                    handled=True,
                    input_name=name,
                    args=args,
                    result=self._unknown_command_result(name),
                )

        canonical_name = command.name
        ctx = command.build_context(
            app=app,
            args=args,
            raw_input=command_text,
            input_name=name,
        )
        result = await command.execute(ctx)
        return CommandExecution(
            handled=True,
            command_name=canonical_name,
            input_name=name,
            args=args,
            result=result,
            command=command,
        )

    async def continue_command(
        self,
        command: BaseCommand,
        app: Any,
        text: str,
    ) -> CommandResult:
        ctx = CommandContext(
            app=app,
            args=[],
            raw_input=text,
            command_name=command.name,
            input_name=command.name,
        )
        return await command.execute(ctx)

    def _unknown_command_result(self, name: str) -> CommandResult:
        matches = self.registry.fuzzy_match(name)
        if matches:
            return CommandResult(
                success=False,
                message=(
                    f"Unknown command: /{name}\n\nDid you mean:\n"
                    + self.registry.format_command_list(matches)
                ),
            )
        return CommandResult(
            success=False,
            message=(
                f"Unknown command: /{name}\n\nAvailable commands:\n"
                + self.registry.format_command_list()
            ),
        )
