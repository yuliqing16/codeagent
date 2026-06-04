"""Markdown-backed dynamic slash commands."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, Iterable

import yaml

from codeflow.commands.base import BaseCommand, CommandAction, CommandContext, CommandResult
from codeflow.config.paths import get_global_config_dir


FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)
AT_FILE_RE = re.compile(r"(?<!\w)@([^\s`]+)")
SHELL_RE = re.compile(r"!\`([^`]+)\`")


def _as_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, Iterable):
        return tuple(str(item) for item in value if str(item).strip())
    return ()


def _as_set(value: Any) -> set[str]:
    return set(_as_tuple(value))


def _read_frontmatter(path: Path) -> tuple[dict[str, Any], str] | None:
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None

    match = FRONTMATTER_RE.match(content)
    if not match:
        return {}, content.strip()

    raw_meta, body = match.groups()
    meta = yaml.safe_load(raw_meta) or {}
    if not isinstance(meta, dict):
        meta = {}
    return meta, body.strip()


def render_command_template(
    template: str,
    args: list[str],
    cwd: Path | str | None = None,
    include_shell: bool = True,
) -> str:
    """Render a Markdown command prompt template."""

    cwd_path = Path(cwd).resolve() if cwd is not None else Path.cwd().resolve()
    args_text = " ".join(args)
    rendered = template.replace("$ARGUMENTS", args_text)

    for index, arg in enumerate(args, start=1):
        rendered = rendered.replace(f"${index}", arg)

    def replace_file(match: re.Match[str]) -> str:
        raw_path = match.group(1).rstrip(".,;:)")
        suffix = match.group(1)[len(raw_path) :]
        path = Path(raw_path)
        if not path.is_absolute():
            path = cwd_path / path
        try:
            resolved = path.resolve(strict=False)
            resolved.relative_to(cwd_path)
        except (OSError, ValueError):
            return match.group(0)
        if not resolved.exists() or not resolved.is_file():
            return match.group(0)
        try:
            content = resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return match.group(0)
        try:
            label = str(resolved.relative_to(cwd_path))
        except ValueError:
            label = str(resolved)
        return f"File: {label}\n```text\n{content}\n```{suffix}"

    def replace_shell(match: re.Match[str]) -> str:
        if not include_shell:
            return match.group(0)
        command = match.group(1).strip()
        if not command:
            return ""
        try:
            completed = subprocess.run(
                command,
                cwd=str(cwd_path),
                shell=True,
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"Shell: {command}\n```text\nError: {exc}\n```"
        output = (completed.stdout or "") + (completed.stderr or "")
        return f"Shell: {command}\n```text\n{output.strip()}\n```"

    rendered = AT_FILE_RE.sub(replace_file, rendered)
    rendered = SHELL_RE.sub(replace_shell, rendered)
    return rendered.strip()


class MarkdownCommand(BaseCommand):
    """A slash command backed by a Markdown prompt template."""

    source = "project"
    run_policy = "agent_turn"

    def __init__(
        self,
        name: str,
        description: str,
        prompt_template: str,
        cwd: Path | str | None = None,
        aliases: Iterable[str] = (),
        category: str = "Workflow",
        usage: str = "",
        argument_hint: str = "",
        allowed_tools: set[str] | None = None,
        mode: str = "",
        model: str = "",
        as_subagent: bool = False,
        allow_writes: bool = False,
        source: str = "project",
    ):
        self.name = name
        self.description = description
        self.prompt_template = prompt_template
        self.cwd = Path(cwd).resolve() if cwd is not None else Path.cwd().resolve()
        self.aliases = tuple(aliases)
        self.category = category
        self.usage = usage or f"/{name} {argument_hint}".strip()
        self.argument_hint = argument_hint
        self.allowed_tools = allowed_tools or set()
        self.mode = mode
        self.model = model
        self.as_subagent = as_subagent
        self.allow_writes = allow_writes
        self.source = source

    async def execute(self, ctx: CommandContext) -> CommandResult:
        prompt = render_command_template(
            self.prompt_template,
            ctx.args,
            cwd=self.cwd,
        )
        payload: dict[str, Any] = {"prompt": prompt}
        if self.allowed_tools:
            payload["allowed_tools"] = sorted(self.allowed_tools)
        if self.mode:
            payload["mode"] = self.mode
        if self.model:
            payload["model"] = self.model
        if self.as_subagent:
            payload["subagent"] = True
            if self.allow_writes:
                payload["allow_writes"] = True
        return CommandResult(
            success=True,
            actions=[CommandAction(type="start_agent_turn", payload=payload)],
        )


class DynamicCommandLoader:
    """Load Markdown commands from user and project command directories."""

    def __init__(
        self,
        project_root: Path | str | None = None,
        user_commands_dir: Path | str | None = None,
    ):
        self.project_root = Path(project_root).resolve() if project_root else Path.cwd().resolve()
        self.user_commands_dir = (
            Path(user_commands_dir).resolve()
            if user_commands_dir is not None
            else get_global_config_dir() / "commands"
        )
        self.project_commands_dir = self.project_root / ".codeflow" / "commands"

    def load_all(self) -> list[MarkdownCommand]:
        commands: dict[str, MarkdownCommand] = {}
        for source, directory in (
            ("user", self.user_commands_dir),
            ("project", self.project_commands_dir),
        ):
            for command in self._load_directory(directory, source=source):
                commands[command.name] = command
        return list(commands.values())

    def _load_directory(self, directory: Path, source: str) -> list[MarkdownCommand]:
        if not directory.exists() or not directory.is_dir():
            return []
        commands = []
        for path in sorted(directory.glob("*.md")):
            parsed = self._load_file(path, source=source)
            if parsed is not None:
                commands.append(parsed)
        return commands

    def _load_file(self, path: Path, source: str) -> MarkdownCommand | None:
        parsed = _read_frontmatter(path)
        if parsed is None:
            return None
        meta, body = parsed
        name = str(meta.get("name") or path.stem).strip()
        if not name:
            return None
        description = str(meta.get("description") or "Run custom prompt command")
        argument_hint = str(
            meta.get("argument-hint")
            or meta.get("argument_hint")
            or ""
        )
        allowed_tools = _as_set(
            meta.get("allowed-tools")
            if "allowed-tools" in meta
            else meta.get("allowed_tools")
        )
        return MarkdownCommand(
            name=name,
            description=description,
            prompt_template=body,
            cwd=self.project_root,
            aliases=_as_tuple(meta.get("aliases") or meta.get("alias")),
            category=str(meta.get("category") or "Workflow"),
            usage=str(meta.get("usage") or ""),
            argument_hint=argument_hint,
            allowed_tools=allowed_tools,
            mode=str(meta.get("mode") or ""),
            model=str(meta.get("model") or ""),
            as_subagent=bool(meta.get("subagent") or meta.get("as_subagent") or False),
            allow_writes=bool(meta.get("allow-writes") or meta.get("allow_writes") or False),
            source=source,
        )
