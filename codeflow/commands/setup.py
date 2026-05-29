"""Shared command registry setup."""

import inspect
from pathlib import Path

from codeflow.commands.base import BaseCommand, CommandContext, CommandResult
from codeflow.commands.builtin import (
    AboutCommand,
    AgentCommand,
    AgentsCommand,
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


class AgentSlashCommand(BaseCommand):
    """Expose a registered subagent directly as a slash command."""

    category = "Agent"
    source = "agent"

    def __init__(self, agent_role):
        self.agent_role = agent_role
        self.name = agent_role.name
        self.description = agent_role.description or f"Invoke subagent {agent_role.name}"
        self.aliases = ()
        self.argument_hint = "[input]"
        self.usage = f"/{self.name} [input]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        agent = getattr(ctx.app, "agent", None)
        if agent is None:
            return CommandResult(success=False, message="Agent not initialized")

        subagent_system = getattr(agent, "subagent_system", None)
        if subagent_system is None:
            agent.initialize_subagent_system()
            subagent_system = agent.subagent_system

        if subagent_system is None:
            return CommandResult(success=False, message="Subagent system not available")

        input_text = " ".join(ctx.args).strip()
        if input_text:
            handle = await subagent_system.spawn(
                input_text,
                agent_type=self.name,
                instructions=self.agent_role.instructions,
                tools=self.agent_role.tools,
                max_turns=self.agent_role.max_turns,
                timeout=self.agent_role.timeout,
            )
            result = await subagent_system.wait_completion(handle.task_id, timeout=self.agent_role.timeout)
            content = result.content if result.success else f"SubAgent failed: {result.error}"
        else:
            content = f"Subagent `{self.name}` loaded and ready."

        return CommandResult(success=True, message=content)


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
    registry.register(AgentsCommand())
    registry.register(AgentCommand())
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
        subagent_system = getattr(agent, "subagent_system", None)
        if subagent_system is not None:
            for name in subagent_system.role_loader.list_names():
                if registry.get(name) is not None:
                    continue
                role = subagent_system.role_loader.resolve(name, model_client=None)
                registry.register(AgentSlashCommand(role))
    return registry
