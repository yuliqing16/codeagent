"""Shared runtime bootstrap for CodeFlow entry points."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from codeflow.agent.context import ContextManager
from codeflow.agent.core import Agent
from codeflow.config.settings import Settings
from codeflow.model.client import OpenAIClient
from codeflow.project_context import load_project_docs_for_path, load_project_docs_into_context
from codeflow.skills.loader import SkillLoader
from codeflow.stats import get_stats
from codeflow.tools.file_ops import (
    BaselineTracker,
    DiffTool,
    EditTool,
    LSTool,
    MultiEditTool,
    PatchApplyTool,
    ReadTool,
    ReadBatchTool,
    RevertTool,
    WriteTool,
)
from codeflow.tools.format import FormatTool
from codeflow.tools.registry import ToolRegistry
from codeflow.tools.repo_map import RepoMapTool
from codeflow.tools.search import GlobTool, GrepTool
from codeflow.tools.shell import BashTool
from codeflow.tools.todo import TodoWriteTool
from codeflow.tools.verify import VerificationStatus, VerifyTool
from codeflow.tools.web import WebFetchTool, WebSearchTool
from codeflow.tools.monitor import BackgroundTaskManager, MonitorTool
from codeflow.tools.agent_tool import AgentTool
from codeflow.agent.subagent.role import AgentRoleLoader
from codeflow.agent.subagent.manager import SubAgentSystem
from codeflow.config.paths import get_global_config_dir, get_project_config_dir
from codeflow.tools.question import AskUserQuestionTool
from codeflow.tools.plan_mode import EnterPlanModeTool, ExitPlanModeTool


@dataclass
class RuntimeComponents:
    model_client: OpenAIClient
    tools: ToolRegistry
    skills: SkillLoader
    agent: Agent
    baseline: BaselineTracker


def _number(value, default):
    return value if isinstance(value, (int, float)) else default


def _bool(value, default):
    return value if isinstance(value, bool) else default


def _string(value, default):
    return value if isinstance(value, str) else default


def _dict(value, default=None):
    return value if isinstance(value, dict) else ({} if default is None else default)


def _tool_timeout_ms(settings: Settings) -> int:
    value = getattr(getattr(settings, "tools", None), "default_timeout_ms", 300000)
    return int(_number(value, 300000))


def _tool_security_level(settings: Settings) -> str:
    value = getattr(getattr(settings, "tools", None), "security_level", "simple")
    return _string(value, "simple").lower()


def _allow_workspace_escape(settings: Settings) -> bool:
    value = getattr(getattr(settings, "tools", None), "allow_workspace_escape", False)
    return _bool(value, False)


def _context_max_tokens(settings: Settings) -> int:
    get_max_context_tokens = getattr(settings, "get_max_context_tokens", None)
    if callable(get_max_context_tokens):
        value = get_max_context_tokens()
        if isinstance(value, int):
            return value
    return int(_number(getattr(settings.agent, "max_context_tokens", None), 200000))


def _configure_context(context: ContextManager, settings: Settings) -> ContextManager:
    context.max_tokens = _context_max_tokens(settings)
    context.compress_threshold = _number(getattr(settings.agent, "compress_threshold", None), context.compress_threshold)
    context.warn_threshold = _number(getattr(settings.agent, "warn_threshold", None), context.warn_threshold)
    context.prune_protect_tokens = int(_number(getattr(settings.agent, "prune_protect_tokens", None), context.prune_protect_tokens))
    context.prune_minimum_tokens = int(_number(getattr(settings.agent, "prune_minimum_tokens", None), context.prune_minimum_tokens))
    return context


def _retry_settings(settings: Settings):
    retry = getattr(settings, "retry", None)
    if isinstance(getattr(retry, "max_attempts", None), int):
        return retry
    return None


def _model_endpoints(settings: Settings):
    endpoints = getattr(getattr(settings, "model", None), "endpoints", None)
    return endpoints if isinstance(endpoints, list) else None


def build_runtime(
    settings: Settings,
    cwd: Optional[str] = None,
    context: Optional[ContextManager] = None,
    on_stream=None,
    on_tool_start=None,
    on_tool_end=None,
    on_subagent=None,
    on_subagent_event=None,
    on_context_compressed=None,
    on_user_question=None,
    on_collaboration_mode_change=None,
) -> RuntimeComponents:
    def record_model_usage(
        model_name: str,
        elapsed_ms: float,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_input_tokens: int = 0,
    ) -> None:
        get_stats().record_api_call(
            model_name=model_name,
            elapsed_ms=elapsed_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
        )

    model_client = OpenAIClient(
        base_url=settings.model.base_url,
        api_key=settings.model.api_key,
        retry_settings=_retry_settings(settings),
        request_params=_dict(getattr(settings.model, "request_params", None)),
        usage_recorder=record_model_usage,
        endpoints=_model_endpoints(settings),
        current_endpoint=_string(
            getattr(settings.model, "current_endpoint", None),
            "default",
        ),
    )
    model_client.current_model = settings.model.current_model

    context = _configure_context(context or ContextManager(), settings)
    workspace_root = Path(cwd).resolve() if cwd else Path.cwd().resolve()

    def load_project_context_for_path(path: Path) -> None:
        load_project_docs_for_path(
            context,
            path,
            workspace_root=workspace_root,
        )

    tools = ToolRegistry()
    read_tracker: set[str] = set()
    read_mtimes: dict[str, float] = {}
    baseline = BaselineTracker()
    bg_manager = BackgroundTaskManager()
    verification_status = VerificationStatus()
    security_level = _tool_security_level(settings)
    allow_workspace_escape = _allow_workspace_escape(settings)

    tools.register(
        ReadTool(
            workspace_root=workspace_root,
            read_tracker=read_tracker,
            read_mtimes=read_mtimes,
            project_context_loader=load_project_context_for_path,
            baseline=baseline,
            allow_workspace_escape=allow_workspace_escape,
        )
    )
    tools.register(
        ReadBatchTool(
            workspace_root=workspace_root,
            read_tracker=read_tracker,
            read_mtimes=read_mtimes,
            project_context_loader=load_project_context_for_path,
            baseline=baseline,
            allow_workspace_escape=allow_workspace_escape,
        )
    )
    tools.register(
        WriteTool(
            workspace_root=workspace_root,
            read_tracker=read_tracker,
            read_mtimes=read_mtimes,
            project_context_loader=load_project_context_for_path,
            baseline=baseline,
            security_level=security_level,
            allow_workspace_escape=allow_workspace_escape,
        )
    )
    tools.register(
        EditTool(
            workspace_root=workspace_root,
            read_tracker=read_tracker,
            read_mtimes=read_mtimes,
            project_context_loader=load_project_context_for_path,
            baseline=baseline,
            security_level=security_level,
            allow_workspace_escape=allow_workspace_escape,
        )
    )
    tools.register(
        MultiEditTool(
            workspace_root=workspace_root,
            read_tracker=read_tracker,
            read_mtimes=read_mtimes,
            project_context_loader=load_project_context_for_path,
            baseline=baseline,
            security_level=security_level,
            allow_workspace_escape=allow_workspace_escape,
        )
    )
    tools.register(
        LSTool(
            workspace_root=workspace_root,
            project_context_loader=load_project_context_for_path,
            allow_workspace_escape=allow_workspace_escape,
        )
    )
    tools.register(
        BashTool(
            timeout_ms=settings.tools.shell.timeout * 1000,
            blocked_commands=settings.tools.shell.blocked_commands,
            workspace_root=workspace_root,
            bg_manager=bg_manager,
            project_context_loader=load_project_context_for_path,
        )
    )
    tools.register(
        GlobTool(
            workspace_root=workspace_root,
            project_context_loader=load_project_context_for_path,
            allow_workspace_escape=allow_workspace_escape,
        )
    )
    tools.register(
        GrepTool(
            workspace_root=workspace_root,
            project_context_loader=load_project_context_for_path,
            allow_workspace_escape=allow_workspace_escape,
        )
    )
    tools.register(DiffTool(workspace_root=workspace_root, baseline=baseline))
    tools.register(RevertTool(workspace_root=workspace_root, baseline=baseline))
    tools.register(PatchApplyTool(workspace_root=workspace_root, baseline=baseline))
    tools.register(FormatTool(workspace_root=workspace_root))
    tools.register(RepoMapTool(workspace_root=workspace_root))
    tools.register(
        VerifyTool(
            workspace_root=workspace_root,
            tracker=verification_status,
            default_timeout_ms=_tool_timeout_ms(settings),
        )
    )
    tools.register(WebFetchTool())
    tools.register(WebSearchTool())
    tools.register(TodoWriteTool())
    tools.register(MonitorTool(bg_manager=bg_manager))

    skills = SkillLoader()
    agent = Agent(
        model_client=model_client,
        context=context,
        tools=tools,
        skills=skills,
        on_stream=on_stream,
        on_tool_start=on_tool_start,
        on_tool_end=on_tool_end,
        on_subagent=on_subagent,
        on_subagent_event=on_subagent_event,
        auto_compress=_bool(getattr(settings.agent, "auto_compress", None), True),
        on_context_compressed=on_context_compressed,
        on_user_question=on_user_question,
        on_collaboration_mode_change=on_collaboration_mode_change,
        default_tool_timeout_ms=_tool_timeout_ms(settings),
        verification_status=verification_status,
        agent_roles=settings.agents if settings.agents else None,
    )

    tools.register(AgentTool(None))  # will be re-assigned below

    # Initialize SubAgentSystem and wire up AgentTool
    project_dir = get_project_config_dir()
    global_dir = get_global_config_dir()
    global_agents = global_dir / "agents"
    project_agents = project_dir / "agents"

    role_loader = AgentRoleLoader(
        global_agents_dir=global_agents if global_agents.exists() else None,
        project_agents_dir=project_agents if project_agents.exists() else None,
        agent_roles=settings.agents if settings.agents else None,
    )

    agent.subagent_system = SubAgentSystem(
        model_client=model_client,
        role_loader=role_loader,
        max_threads=settings.subagent.max_threads,
        max_depth=settings.subagent.max_depth,
        on_event=on_subagent_event,
        create_subagent_context=agent._create_subagent_context,
        create_subagent_tool_registry=agent._create_subagent_tool_registry,
        parent_messages=list(agent.context.conversation_layer.messages),
    )

    # Re-register AgentTool with proper subagent_system reference
    tools._tools["Agent"] = AgentTool(agent.subagent_system)
    tools.register(AskUserQuestionTool(on_user_question=on_user_question))
    tools.register(EnterPlanModeTool(agent))
    tools.register(ExitPlanModeTool(agent))
    load_project_docs_into_context(agent.context, cwd=str(workspace_root))

    return RuntimeComponents(
        model_client=model_client,
        tools=tools,
        skills=skills,
        agent=agent,
        baseline=baseline,
    )
