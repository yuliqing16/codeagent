"""Agent role resolution with TOML-based custom agent definitions."""

from __future__ import annotations

import tomllib
from pathlib import Path
from codeflow.agent.subagent.types import AgentRoleConfig

BUILTIN_ROLES: dict[str, AgentRoleConfig] = {
    "general-purpose": AgentRoleConfig(
        name="general-purpose",
        description="General-purpose agent for executing complex multi-step tasks autonomously",
        instructions=(
            "You are a focused coding assistant running as an isolated subagent with a STRICT time budget. "
            "Complete the assigned task with MINIMAL tool calls (aim for 1-2). "
            "Stop IMMEDIATELY once you have enough information to answer — do NOT explore further. "
            "Your task is SPECIFIC and NARROW; do NOT expand it. "
            "Return a clear, concise summary. Limit your response to the essential facts."
        ),
        tools=None,
        allow_writes=True,
        max_turns=3,
        timeout=300.0,
    ),
    "explore": AgentRoleConfig(
        name="explore",
        description="Fast agent specialized for exploring codebases",
        instructions=(
            "You are a fast agent specialized for exploring codebases with a STRICT time budget. "
            "Use the FEWEST possible tool calls to find what is needed (aim for 1-2). "
            "STOP IMMEDIATELY once you have the answer. Do NOT write or modify any files. "
            "Do NOT read entire files when a Grep or Glob suffices. "
            "Don't explore beyond the specific task. Report back concisely in a few sentences."
        ),
        tools=["Glob", "Grep", "Read", "LS", "Bash"],
        allow_writes=False,
        max_turns=3,
        timeout=300.0,
    ),
    "plan": AgentRoleConfig(
        name="plan",
        description="Software architect agent for designing implementation plans",
        instructions=(
            "You are a software architect agent for designing implementation plans. "
            "Analyze the codebase and design clear implementation steps with MINIMAL tool calls (aim for 1-2). "
            "STOP IMMEDIATELY once you have enough context. Do NOT write or modify any files. "
            "Do NOT read files that are not directly relevant. "
            "Do NOT explore beyond the specific architecture question asked. "
            "Return a structured, concise implementation plan."
        ),
        tools=["Glob", "Grep", "Read", "LS"],
        allow_writes=False,
        max_turns=3,
        timeout=300.0,
    ),
}


class AgentRoleLoader:
    def __init__(
        self,
        global_agents_dir: Path | None = None,
        project_agents_dir: Path | None = None,
    ) -> None:
        self._global_dir = global_agents_dir
        self._project_dir = project_agents_dir

    def resolve(
        self,
        agent_type: str,
        model_client=None,
    ) -> AgentRoleConfig:
        base = BUILTIN_ROLES.get(agent_type)
        base = base or BUILTIN_ROLES.get("general-purpose", list(BUILTIN_ROLES.values())[0])

        for search_dir in [self._global_dir, self._project_dir]:
            if search_dir is None:
                continue
            toml_path = search_dir / f"{agent_type}.toml"
            if not toml_path.exists():
                continue
            parsed = self._parse_toml(toml_path)
            if parsed is not None:
                base = parsed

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
        for search_dir in [self._global_dir, self._project_dir]:
            if search_dir is None or not search_dir.exists():
                continue
            for file in search_dir.glob("*.toml"):
                names.add(file.stem)
        return sorted(names)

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
            max_turns=int(agent_block.get("max_turns", 3)),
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