"""Agent role resolution with TOML-based custom agent definitions."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import TYPE_CHECKING
from codeflow.agent.subagent.types import AgentRoleConfig

if TYPE_CHECKING:
    from codeflow.config.settings import AgentRoleEntry

BUILTIN_ROLES: dict[str, AgentRoleConfig] = {
    "general-purpose": AgentRoleConfig(
        name="general-purpose",
        description="General-purpose agent for executing complex multi-step tasks autonomously",
        instructions=(
            "You are a focused coding assistant running as an isolated subagent. "
            "Complete the assigned task efficiently using available tools as needed. "
            "Return a clear, concise summary of what you did."
        ),
        tools=None,
        allow_writes=True,
        max_turns=10,
        timeout=300.0,
    ),
    "explore": AgentRoleConfig(
        name="explore",
        description="Fast agent specialized for exploring codebases",
        instructions=(
            "You are a fast agent specialized for exploring codebases. "
            "Use the fewest possible tool calls to find what is needed. "
            "STOP once you have the answer. Do NOT write or modify any files. "
            "Do NOT read entire files when a Grep or Glob suffices. "
            "Don't explore beyond the specific task. Report back concisely in a few sentences."
        ),
        tools=["Glob", "Grep", "Read", "LS", "Bash"],
        allow_writes=False,
        max_turns=8,
        timeout=300.0,
    ),
    "plan": AgentRoleConfig(
        name="plan",
        description="Software architect agent for designing implementation plans",
        instructions=(
            "You are a software architect agent for designing implementation plans. "
            "Analyze the codebase and design clear implementation steps. "
            "STOP once you have enough context. Do NOT write or modify any files. "
            "Do NOT read files that are not directly relevant. "
            "Do NOT explore beyond the specific architecture question asked. "
            "Return a structured, concise implementation plan."
        ),
        tools=["Glob", "Grep", "Read", "LS"],
        allow_writes=False,
        max_turns=8,
        timeout=300.0,
    ),
}


class AgentRoleLoader:
    def __init__(
        self,
        global_agents_dir: Path | None = None,
        project_agents_dir: Path | None = None,
        agent_roles: list[AgentRoleEntry] | None = None,
        default_max_turns: int = 50,
        default_timeout: float = 1800.0,
    ) -> None:
        self._global_dir = global_agents_dir
        self._project_dir = project_agents_dir
        self._default_max_turns = int(default_max_turns)
        self._default_timeout = float(default_timeout)
        self._agent_roles: dict[str, AgentRoleEntry] = {}
        if agent_roles:
            for entry in agent_roles:
                self._agent_roles[entry.name] = entry

    def resolve(
        self,
        agent_type: str,
        model_client=None,
    ) -> AgentRoleConfig:
        agent_type = (agent_type or "general-purpose").strip() or "general-purpose"
        base = BUILTIN_ROLES.get(agent_type)

        # Check config-based agent roles (from settings.agents)
        if agent_type in self._agent_roles:
            base = self._entry_to_config(self._agent_roles[agent_type])

        # Fallback: check TOML files (backward compat)
        for search_dir in [self._global_dir, self._project_dir]:
            if search_dir is None:
                continue
            toml_path = search_dir / f"{agent_type}.toml"
            if not toml_path.exists():
                continue
            parsed = self._parse_toml(toml_path)
            if parsed is not None:
                base = parsed

        if base is None:
            raise ValueError(f"Unknown subagent type: {agent_type}")

        base = self._clone_config(base)
        base.max_turns = self._default_max_turns
        base.timeout = self._default_timeout

        if model_client is not None and base.model is not None:
            if not self._model_exists(base.model, model_client):
                base = AgentRoleConfig(
                    name=base.name,
                    description=base.description,
                    instructions=base.instructions,
                    model=None,
                    tools=base.tools,
                    allow_writes=base.allow_writes,
                    max_turns=base.max_turns,
                    timeout=base.timeout,
                    fork_turns=base.fork_turns,
                    nickname=base.nickname,
                )

        return base

    def list_names(self) -> list[str]:
        names: set[str] = set(BUILTIN_ROLES.keys())
        names.update(self._agent_roles.keys())
        for search_dir in [self._global_dir, self._project_dir]:
            if search_dir is None or not search_dir.exists():
                continue
            for file in search_dir.glob("*.toml"):
                names.add(file.stem)
        return sorted(names)

    @staticmethod
    def _clone_config(config: AgentRoleConfig) -> AgentRoleConfig:
        return AgentRoleConfig(
            name=config.name,
            description=config.description,
            instructions=config.instructions,
            model=config.model,
            tools=list(config.tools) if config.tools is not None else None,
            allow_writes=config.allow_writes,
            max_turns=config.max_turns,
            timeout=config.timeout,
            fork_turns=config.fork_turns,
            nickname=config.nickname,
        )

    @staticmethod
    def _entry_to_config(entry: AgentRoleEntry) -> AgentRoleConfig:
        """Convert an AgentRoleEntry from settings to an AgentRoleConfig."""
        return AgentRoleConfig(
            name=entry.name,
            description=entry.description,
            instructions=entry.instructions,
            model=entry.model,
            tools=list(entry.tools) if entry.tools else None,
            allow_writes=entry.allow_writes,
            max_turns=entry.max_turns,
            timeout=entry.timeout,
            fork_turns=entry.fork_turns,
            nickname=entry.nickname,
        )

    @staticmethod
    def _parse_toml(path: Path) -> AgentRoleConfig | None:
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

        name = str(data.get("name", path.stem))
        description = str(data.get("description", ""))
        agent_block = data.get("agent", {}) or {}
        developer_block = data.get("developer", {}) or {}
        display_block = data.get("display", {}) or {}

        return AgentRoleConfig(
            name=name,
            description=description,
            instructions=str(developer_block.get("instructions", "")),
            model=str(agent_block["model"]) if "model" in agent_block else None,
            tools=(
                [str(t) for t in agent_block["tools"]]
                if isinstance(agent_block.get("tools"), list)
                else None
            ),
            allow_writes=bool(agent_block.get("allow_writes", False)),
            max_turns=int(agent_block.get("max_turns", 10)),
            timeout=float(agent_block.get("timeout", 300)),
            fork_turns=(
                int(agent_block["fork_turns"])
                if "fork_turns" in agent_block
                else None
            ),
            nickname=str(display_block["nickname"]) if "nickname" in display_block else None,
        )

    @staticmethod
    def _model_exists(model_ref: str, model_client) -> bool:
        try:
            available = getattr(model_client, "list_models", None)
            if available is None:
                return True
            models = available()
            if isinstance(models, list):
                for m in models:
                    mid = getattr(m, "id", getattr(m, "raw_id", None))
                    if mid == model_ref:
                        return True
            return True
        except Exception:
            return True
