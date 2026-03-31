"""Shared command registry setup."""

from codeflow.commands.builtin import (
    AboutCommand,
    AuthCommand,
    ChatCommand,
    ClearCommand,
    CompressCommand,
    ExportCommand,
    HelpCommand,
    InitCommand,
    ModelCommand,
    QuitCommand,
    SkillCommand,
    SkillsCommand,
    StatsCommand,
    ToolsCommand,
)
from codeflow.commands.registry import CommandRegistry


def build_builtin_command_registry() -> CommandRegistry:
    registry = CommandRegistry()
    registry.register(HelpCommand())
    registry.register(ClearCommand())
    registry.register(AboutCommand())
    registry.register(ToolsCommand())
    registry.register(SkillsCommand())
    registry.register(SkillCommand())
    registry.register(QuitCommand())
    registry.register(ModelCommand())
    registry.register(AuthCommand())
    registry.register(ChatCommand())
    registry.register(ExportCommand())
    registry.register(CompressCommand())
    registry.register(InitCommand())
    registry.register(StatsCommand())
    return registry
