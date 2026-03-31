"""Shared runtime bootstrap for CodeFlow entry points."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from codeflow.agent.context import ContextManager
from codeflow.agent.core import Agent
from codeflow.config.settings import Settings
from codeflow.model.client import OpenAIClient
from codeflow.project_context import load_project_docs_into_context
from codeflow.skills.loader import SkillLoader
from codeflow.tools.file_ops import LSTool, ReadTool, WriteTool
from codeflow.tools.registry import ToolRegistry
from codeflow.tools.search import GlobTool, GrepTool
from codeflow.tools.shell import BashTool
from codeflow.tools.todo import TodoWriteTool
from codeflow.tools.web import WebFetchTool, WebSearchTool


@dataclass
class RuntimeComponents:
    model_client: OpenAIClient
    tools: ToolRegistry
    skills: SkillLoader
    agent: Agent


def build_runtime(
    settings: Settings,
    cwd: Optional[str] = None,
    context: Optional[ContextManager] = None,
    on_stream=None,
    on_tool_start=None,
    on_tool_end=None,
    on_subagent=None,
) -> RuntimeComponents:
    model_client = OpenAIClient(base_url=settings.model.base_url, api_key=settings.model.api_key)
    model_client.current_model = settings.model.current_model

    tools = ToolRegistry()
    read_tracker: set[str] = set()

    tools.register(ReadTool(read_tracker=read_tracker))
    tools.register(WriteTool(read_tracker=read_tracker))
    tools.register(LSTool())
    tools.register(
        BashTool(
            timeout_ms=settings.tools.shell.timeout * 1000,
            blocked_commands=settings.tools.shell.blocked_commands,
        )
    )
    tools.register(GlobTool())
    tools.register(GrepTool())
    tools.register(WebFetchTool())
    tools.register(WebSearchTool())
    tools.register(TodoWriteTool())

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
    )
    load_project_docs_into_context(agent.context, cwd=str(Path(cwd).resolve()) if cwd else None)

    return RuntimeComponents(model_client=model_client, tools=tools, skills=skills, agent=agent)
