"""Shared command registry setup."""

from codeflow.commands.builtin import (
    AboutCommand,
    AuthCommand,
    ChatCommand,
    ClearCommand,
    CompressCommand,
    DiffCommand,
    EvalCommand,
    ExportCommand,
    FormatCommand,
    HelpCommand,
    InitCommand,
    ModelCommand,
    MonitorCommand,
    QuitCommand,
    RevertCommand,
    SkillCommand,
    SkillsCommand,
    StatsCommand,
    ToolsCommand,
    VerifyCommand,
)
from codeflow.commands.registry import CommandRegistry


def build_builtin_command_registry() -> CommandRegistry:
    registry = CommandRegistry()
    registry.register(HelpCommand())
    registry.register(ClearCommand())
    registry.register(AboutCommand())
    registry.register(ToolsCommand())
    registry.register(VerifyCommand())
    registry.register(DiffCommand())
    registry.register(FormatCommand())
    registry.register(RevertCommand())
    registry.register(EvalCommand())
    registry.register(MonitorCommand())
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
