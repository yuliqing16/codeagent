"""Shared command registry setup."""

import inspect
from pathlib import Path

from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.commands.builtin import (
    AboutCommand,
    AuthCommand,
    ChatCommand,
    ClearCommand,
    CompressCommand,
    CopyCommand,
    DiffCommand,
    EndpointsCommand,
    EvalCommand,
    ExportCommand,
    FormatCommand,
    HelpCommand,
    InitCommand,
    MentionCommand,
    ModelCommand,
    MonitorCommand,
    NewCommand,
    PlanCommand,
    BuildCommand,
    QuitCommand,
    ResumeCommand,
    RevertCommand,
    ReviewCommand,
    SkillCommand,
    SkillsCommand,
    StatsCommand,
    StatusCommand,
    ToolsCommand,
    VerifyCommand,
)
from codeflow.commands.dynamic import DynamicCommandLoader
from codeflow.commands.registry import CommandRegistry


class SkillSlashCommand(BaseCommand):
    """Expose a loaded skill directly as a slash command."""

    category = "Skills"
    source = "skill"
    run_policy = "agent_turn"

    def __init__(self, skill):
        self.skill = skill
        self.name = skill.name
        self.description = skill.description or f"Activate skill {skill.name}"
        self.aliases = ()
        self.argument_hint = "[input]"
        self.usage = f"/{self.name} [input]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        input_text = " ".join(ctx.args).strip()
        result = ctx.app.agent.execute_skill(self.name, input_text)
        if inspect.isawaitable(result):
            result = await result
        return CommandResult(success=not str(result).lower().startswith("error:"), message=str(result))


def build_builtin_command_registry(
    cwd: str | Path | None = None,
    agent=None,
    include_dynamic: bool = True,
) -> CommandRegistry:
    registry = CommandRegistry()
    registry.register(HelpCommand())
    registry.register(ClearCommand())
    registry.register(AboutCommand())
    registry.register(ToolsCommand())
    registry.register(StatusCommand())
    registry.register(PlanCommand())
    registry.register(BuildCommand())
    registry.register(ReviewCommand())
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
    registry.register(EndpointsCommand())
    registry.register(AuthCommand())
    registry.register(ChatCommand())
    registry.register(NewCommand())
    registry.register(ResumeCommand())
    registry.register(CopyCommand())
    registry.register(ExportCommand())
    registry.register(MentionCommand())
    registry.register(CompressCommand())
    registry.register(InitCommand())
    registry.register(StatsCommand())
    if include_dynamic:
        loader = DynamicCommandLoader(project_root=cwd or Path.cwd())
        for command in loader.load_all():
            registry.register(command)
    if agent is not None:
        skills = getattr(getattr(agent, "skills", None), "skills", {})
        if isinstance(skills, dict):
            for skill in skills.values():
                if registry.get(skill.name) is None:
                    registry.register(SkillSlashCommand(skill))
    return registry
