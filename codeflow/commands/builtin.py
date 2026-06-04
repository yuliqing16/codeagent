"""Built-in slash commands"""

import sys
import platform
import types
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from codeflow import __version__
from codeflow.commands.base import BaseCommand, CommandAction, CommandContext, CommandResult
from codeflow.collaboration import CollaborationMode
from codeflow.config.settings import ModelEndpointSettings
from codeflow.eval.runner import (
    format_eval_report,
    load_eval_tasks,
    run_eval_tasks,
    write_eval_report,
)
from codeflow.stats import get_stats
from codeflow.stats_context import collect_stats_data
from codeflow.tools.skills import ActivateSkillTool


class HelpCommand(BaseCommand):
    """Show help for available commands"""
    
    name = "help"
    description = "Show help for available commands"
    aliases = ("?",)
    category = "Help"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        return CommandResult(
            success=True,
            message="Available commands:\n" + ctx.app.command_registry.format_command_list(),
        )


class ClearCommand(BaseCommand):
    """Clear conversation context"""
    
    name = "clear"
    description = "Clear conversation context"
    category = "Session"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        ctx.app.action_clear_context()
        return CommandResult(success=True, message="Context cleared")


class AboutCommand(BaseCommand):
    """Show system information"""
    
    name = "about"
    description = "Show system information"
    category = "Help"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        model_client = getattr(ctx.app, "model_client", None)
        if model_client is None and getattr(ctx.app, "agent", None) is not None:
            model_client = getattr(ctx.app.agent, "model_client", None)
        model = getattr(model_client, "current_model", None) or "Not selected"
        info = [
            f"CodeFlow v{__version__}",
            f"Python {sys.version.split()[0]}",
            f"Platform: {platform.system()} {platform.release()}",
            f"Model: {model}",
        ]
        return CommandResult(success=True, message="\n".join(info))


class ToolsCommand(BaseCommand):
    """List available tools"""
    
    name = "tools"
    description = "List available tools"
    category = "Debug"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        tools = ctx.app.tools.list_names()
        if tools:
            lines = ["Available tools:"]
            for tool in tools:
                lines.append(f"  - {tool}")
            return CommandResult(success=True, message="\n".join(lines))
        return CommandResult(success=True, message="No tools available")


class StatusCommand(BaseCommand):
    """Show current runtime status."""

    name = "status"
    description = "Show model, context, verification, and task status"
    category = "Context"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        app = ctx.app
        context = getattr(getattr(app, "agent", None), "context", None)
        settings = getattr(app, "settings", None)
        model_client = getattr(app, "model_client", None)
        if model_client is None and getattr(app, "agent", None) is not None:
            model_client = getattr(app.agent, "model_client", None)

        model = getattr(model_client, "current_model", None) or "Not selected"
        token_text = "unknown"
        if context is not None:
            current = context.count_rendered_tokens()
            max_tokens = (
                settings.get_max_context_tokens()
                if settings is not None and hasattr(settings, "get_max_context_tokens")
                else getattr(context, "max_tokens", 0)
            )
            token_text = f"{current} / {max_tokens}"

        verification = "not_run"
        agent = getattr(app, "agent", None)
        status = getattr(agent, "verification_status", None)
        if status is not None:
            verification = getattr(status, "last_status", "not_run")

        skills = []
        if agent is not None and hasattr(agent, "list_skills"):
            try:
                skills = agent.list_skills()
            except Exception:
                skills = []

        lines = [
            "Status",
            f"  Model: {model}",
            f"  Context: {token_text}",
            f"  Verification: {verification}",
            f"  Skills: {len(skills)} loaded",
        ]
        return CommandResult(success=True, message="\n".join(lines))


class BuildCommand(BaseCommand):
    """Switch to Build (default) collaboration mode."""

    name = "build"
    description = "Switch to Build mode"
    category = "Workflow"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        actions = [
            CommandAction(
                type="set_mode",
                payload={"mode": CollaborationMode.BUILD.value},
            )
        ]
        return CommandResult(
            success=True,
            message="Build mode enabled",
            actions=actions,
        )


class PlanCommand(BaseCommand):
    """Enter planning mode and optionally start a planning turn."""

    name = "plan"
    description = "Enter Plan mode or start a planning request"
    category = "Workflow"
    argument_hint = "[prompt]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        prompt = " ".join(ctx.args).strip()
        actions = [
            CommandAction(
                type="set_mode",
                payload={"mode": CollaborationMode.PLAN.value},
            )
        ]
        if prompt:
            actions.append(
                CommandAction(
                    type="start_agent_turn",
                    payload={
                        "prompt": prompt,
                        "mode": CollaborationMode.PLAN.value,
                    },
                )
            )
        return CommandResult(
            success=True,
            message="Plan mode enabled" if not prompt else "",
            actions=actions,
        )


class ReviewCommand(BaseCommand):
    """Start a code review workflow."""

    name = "review"
    description = "Review code changes or a target path"
    category = "Workflow"
    argument_hint = "[target]"
    run_policy = "agent_turn"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        target = " ".join(ctx.args).strip() or "the current working tree changes"
        prompt = (
            "Review the code for bugs, regressions, security issues, and missing tests. "
            f"Focus on {target}. Lead with findings ordered by severity and include file/line references where possible."
        )
        return CommandResult(
            success=True,
            actions=[
                CommandAction(
                    type="start_agent_turn",
                    payload={
                        "prompt": prompt,
                        "allowed_tools": ["Read", "LS", "Glob", "Grep", "Diff", "RepoMap"],
                    },
                )
            ],
        )


class VerifyCommand(BaseCommand):
    """Run project verification."""

    name = "verify"
    description = "Run verification command or auto-detected tests"
    category = "Workflow"
    argument_hint = "[command]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        tool = ctx.app.tools.get("Verify")
        if tool is None:
            return CommandResult(success=False, message="Verify tool is not available")
        command = " ".join(ctx.args).strip() or None
        try:
            result = await tool.execute(command=command)
        except Exception as exc:
            return CommandResult(success=False, message=f"Verification error: {exc}")
        is_error = isinstance(result, str) and result.lower().startswith(("verification: error", "error:"))
        return CommandResult(success=not is_error, message=result)


class DiffCommand(BaseCommand):
    """Show CodeFlow-tracked changes."""

    name = "diff"
    description = "Show tracked file changes"
    category = "Repo"
    argument_hint = "[file]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        tool = ctx.app.tools.get("Diff")
        if tool is None:
            return CommandResult(success=False, message="Diff tool is not available")
        file_path = ctx.args[0] if ctx.args else None
        try:
            result = await tool.execute(file_path=file_path)
        except Exception as exc:
            return CommandResult(success=False, message=f"Diff error: {exc}")
        is_error = isinstance(result, str) and result.lower().startswith("error:")
        return CommandResult(success=not is_error, message=result)


class FormatCommand(BaseCommand):
    """Format a source file."""

    name = "format"
    description = "Format a source file"
    category = "Repo"
    argument_hint = "<file>"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /format <absolute-file-path>")
        tool = ctx.app.tools.get("Format")
        if tool is None:
            return CommandResult(success=False, message="Format tool is not available")
        try:
            result = await tool.execute(file_path=ctx.args[0])
        except Exception as exc:
            return CommandResult(success=False, message=f"Format error: {exc}")
        is_error = isinstance(result, str) and result.lower().startswith("error:")
        return CommandResult(success=not is_error, message=result)


class RevertCommand(BaseCommand):
    """Revert CodeFlow-tracked changes."""

    name = "revert"
    description = "Revert a file to CodeFlow's session snapshot"
    category = "Repo"
    argument_hint = "<file>"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /revert <absolute-file-path>")
        tool = ctx.app.tools.get("RevertOwnChanges")
        if tool is None:
            return CommandResult(success=False, message="RevertOwnChanges tool is not available")
        try:
            result = await tool.execute(file_path=ctx.args[0])
        except Exception as exc:
            return CommandResult(success=False, message=f"Revert error: {exc}")
        is_error = isinstance(result, str) and result.lower().startswith("error:")
        return CommandResult(success=not is_error, message=result)


class EvalCommand(BaseCommand):
    """Run a CodeFlow eval task file."""

    name = "eval"
    description = "Run eval tasks from a JSON or JSONL file"
    category = "Debug"
    argument_hint = "<tasks.jsonl|tasks.json>"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /eval <tasks.jsonl|tasks.json>")
        args = list(ctx.args)
        report_path: Path | None = None
        if "--report" in args:
            index = args.index("--report")
            if index + 1 >= len(args):
                return CommandResult(success=False, message="Usage: /eval <tasks-file> --report <report.md>")
            report_path = Path(args[index + 1])
            del args[index : index + 2]
        task_path = Path(args[0])
        try:
            tasks = load_eval_tasks(task_path)
            results = await run_eval_tasks(tasks, agent_factory=lambda task: ctx.app.agent)
            report = format_eval_report(results)
            if report_path is not None:
                write_eval_report(report_path, results)
                report = f"{report}\n\nReport: {report_path}"
            return CommandResult(success=all(result.success for result in results), message=report)
        except Exception as exc:
            return CommandResult(success=False, message=f"Eval failed: {exc}")


class MonitorCommand(BaseCommand):
    """Control background shell tasks."""

    name = "monitor"
    description = "List, read, or stop background tasks"
    aliases = ("ps", "stop")
    category = "Debug"
    argument_hint = "<list|read|stop>"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        tool = ctx.app.tools.get("Monitor")
        if tool is None:
            return CommandResult(success=False, message="Monitor tool is not available")
        if ctx.input_name == "ps":
            result = await tool.execute(action="list")
            is_error = isinstance(result, str) and result.lower().startswith("error:")
            return CommandResult(success=not is_error, message=result)
        if ctx.input_name == "stop":
            if not ctx.args:
                return CommandResult(success=True, message="Usage: /stop <task_id> [SIGTERM|SIGINT|SIGKILL]")
            signal = ctx.args[1] if len(ctx.args) >= 2 else "SIGTERM"
            result = await tool.execute(action="stop", task_id=ctx.args[0], sig=signal)
            is_error = isinstance(result, str) and result.lower().startswith("error:")
            return CommandResult(success=not is_error, message=result)
        if not ctx.args:
            return CommandResult(
                success=True,
                message="Usage: /monitor <list|read|stop> [task_id] [lines|signal]",
            )
        action = ctx.args[0]
        if action == "list":
            result = await tool.execute(action="list")
        elif action == "read":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /monitor read <task_id> [lines]")
            lines = int(ctx.args[2]) if len(ctx.args) >= 3 and ctx.args[2].isdigit() else 50
            result = await tool.execute(action="read", task_id=ctx.args[1], lines=lines)
        elif action == "stop":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /monitor stop <task_id> [SIGTERM|SIGINT|SIGKILL]")
            signal = ctx.args[2] if len(ctx.args) >= 3 else "SIGTERM"
            result = await tool.execute(action="stop", task_id=ctx.args[1], sig=signal)
        else:
            return CommandResult(success=True, message=f"Unknown monitor action: {action}")
        is_error = isinstance(result, str) and result.lower().startswith("error:")
        return CommandResult(success=not is_error, message=result)


class AgentsCommand(BaseCommand):
    """List available subagents (built-in + custom)"""

    name = "agents"
    description = "List available subagents"
    category = "Agent"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        agent = getattr(ctx.app, "agent", None)
        if agent is None:
            return CommandResult(success=True, message="No agents available (agent not initialized)")

        subagent_system = getattr(agent, "subagent_system", None)
        if subagent_system is None:
            return CommandResult(success=True, message="No subagent system initialized. Run a task first.")

        try:
            role_names = subagent_system.role_loader.list_names()
        except Exception:
            role_names = []

        if not role_names:
            return CommandResult(success=True, message="No subagents available")

        lines = ["Available subagents:"]
        for name in role_names:
            role = subagent_system.role_loader.resolve(name, model_client=None)
            source = "built-in" if name in ("general-purpose", "explore", "plan") else "custom"
            nick = f" [{role.nickname}]" if role.nickname else ""
            tools_info = f" (tools: {', '.join(role.tools)})" if role.tools else " (all tools)"
            writes = " [write]" if role.allow_writes else ""
            lines.append(
                f"  • {name}{nick} — {source}{writes}{tools_info}"
            )
        return CommandResult(success=True, message="\n".join(lines))


class AgentCommand(BaseCommand):
    """Invoke a specific subagent"""

    name = "agent"
    description = "Invoke a specific subagent (e.g. /agent explore Search for async patterns)"
    category = "Agent"
    argument_hint = "<agent_type> [input]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /agent <agent_type> [input]")

        agent_type = ctx.args[0]
        input_text = " ".join(ctx.args[1:]) if len(ctx.args) > 1 else ""

        if not input_text:
            agent = getattr(ctx.app, "agent", None)
            subagent_system = getattr(agent, "subagent_system", None) if agent else None
            if subagent_system is None:
                return CommandResult(success=True, message=f"Agent `{agent_type}` — type /agent {agent_type} <prompt> to invoke")

            try:
                role = subagent_system.role_loader.resolve(agent_type, model_client=subagent_system.model_client)
            except ValueError as exc:
                return CommandResult(success=False, message=str(exc))
            content = (
                f"Agent `{role.name}`: {role.description}\n"
                f"  Tools: {', '.join(role.tools) if role.tools else 'all'}\n"
                f"  Writes: {'allowed' if role.allow_writes else 'disabled'}\n"
                f"  Max turns: {role.max_turns}, Timeout: {role.timeout}s\n"
                f"\nUsage: /agent {agent_type} <prompt>"
            )
            return CommandResult(success=True, message=content)

        return CommandResult(
            success=True,
            actions=[
                CommandAction(
                    type="start_agent_turn",
                    payload={
                        "prompt": input_text,
                        "subagent": True,
                        "subagent_type": agent_type,
                    },
                )
            ],
        )


class SkillsCommand(BaseCommand):
    """List available skills"""
    
    name = "skills"
    description = "List available skills"
    category = "Skills"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        agent = getattr(ctx.app, "agent", None)
        if agent is None or not hasattr(agent, "list_skills"):
            return CommandResult(success=True, message="No skills available (agent not initialized)")
        try:
            skills = agent.list_skills()
        except Exception:
            skills = []
        if skills:
            lines = ["Available skills:"]
            for skill in skills:
                lines.append(f"  - {skill}")
            return CommandResult(success=True, message="\n".join(lines))
        return CommandResult(success=True, message="No skills available")


class SkillCommand(BaseCommand):
    """Manually activate a skill"""
    
    name = "skill"
    description = "Activate a specific skill (e.g. /skill code-review [input])"
    category = "Skills"
    argument_hint = "<name> [input]"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /skill <name> [input]")
        
        name = ctx.args[0]
        input_text = " ".join(ctx.args[1:]) if len(ctx.args) > 1 else ""
        
        try:
            tool = ActivateSkillTool(ctx.app.agent)
            result = await tool.execute(name, input_text)
            return CommandResult(success=True, message=result)
        except Exception as e:
            return CommandResult(success=False, message=f"Error activating skill: {e}")


class QuitCommand(BaseCommand):
    """Exit the application"""

    name = "quit"
    description = "Exit the application"
    aliases = ("exit", "q")
    category = "Session"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        ctx.app.exit()
        return CommandResult(success=True, message="Goodbye!")


class ExportCommand(BaseCommand):
    """Export conversation"""
    
    name = "export"
    description = "Export conversation history"
    category = "Session"
    argument_hint = "[path.md]"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        session_manager = getattr(ctx.app, "session_manager", None)
        if session_manager is None:
            return CommandResult(success=False, message="Session manager not available in this mode.")
        session = session_manager.get_current_session()
        if session is None:
            return CommandResult(success=False, message="No active session to export.")

        if ctx.args:
            export_path = Path(ctx.args[0]).expanduser()
        else:
            export_dir = Path.cwd() / ".codeflow" / "exports"
            export_dir.mkdir(parents=True, exist_ok=True)
            session_id = getattr(session, "id", "session") or "session"
            export_path = export_dir / f"{session_id}.md"
        if not export_path.is_absolute():
            export_path = (Path.cwd() / export_path).resolve(strict=False)
        export_path.parent.mkdir(parents=True, exist_ok=True)

        title = getattr(session, "title", "") or getattr(session, "id", "Session")
        model = getattr(session, "model", "") or getattr(ctx.app.model_client, "current_model", "")
        lines = [
            "# CodeFlow Session Export",
            "",
            f"- Session: {getattr(session, 'id', '')}",
            f"- Title: {title}",
            f"- Model: {model}",
            f"- Exported: {datetime.now().isoformat(timespec='seconds')}",
            "",
        ]
        summary = getattr(session, "summary", "")
        if not isinstance(summary, str):
            summary = ""
        if summary:
            lines.extend(["## Summary", "", summary, ""])
        lines.append("## Messages")
        lines.append("")
        for message in getattr(session, "messages", []):
            role = str(getattr(message, "role", "message") or "message")
            kind = getattr(message, "kind", "chat")
            if not isinstance(kind, str):
                kind = "chat"
            content = getattr(message, "content", "") or ""
            if not isinstance(content, str):
                content = str(content)
            suffix = f" ({kind})" if kind != "chat" else ""
            lines.extend([f"### {role.capitalize()}{suffix}", "", content, ""])

        export_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        return CommandResult(success=True, message=f"Exported session to {export_path}")


class MentionCommand(BaseCommand):
    """Load files into the current context."""

    name = "mention"
    description = "Add files or directories to context"
    category = "Context"
    argument_hint = "<file|dir>..."

    MAX_FILES = 40
    MAX_BYTES = 512_000

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(success=True, message="Usage: /mention <file|dir> [...]")

        loaded: list[str] = []
        skipped: list[str] = []
        for raw_path in ctx.args:
            for path in self._expand_paths(Path(raw_path).expanduser()):
                if len(loaded) >= self.MAX_FILES:
                    skipped.append(f"{path} (limit reached)")
                    continue
                try:
                    if path.stat().st_size > self.MAX_BYTES:
                        skipped.append(f"{path} (too large)")
                        continue
                    content = path.read_text(encoding="utf-8")
                    mtime = path.stat().st_mtime
                except (OSError, UnicodeDecodeError) as exc:
                    skipped.append(f"{path} ({exc})")
                    continue
                path_str = str(path.resolve(strict=False))
                agent = getattr(ctx.app, "agent", None)
                context = getattr(agent, "context", None) if agent else None
                if context is not None:
                    context.add_file(path_str, content, mtime)
                session_manager = getattr(ctx.app, "session_manager", None)
                if session_manager is not None:
                    session_manager.add_file(path_str, content, mtime)
                loaded.append(path_str)

        if not loaded:
            detail = "\n".join(f"  - {item}" for item in skipped[:10])
            return CommandResult(success=False, message=f"No files mentioned.\n{detail}".rstrip())

        plural = "file" if len(loaded) == 1 else "files"
        message = f"Mentioned {len(loaded)} {plural}:\n" + "\n".join(f"  - {path}" for path in loaded)
        if skipped:
            message += f"\nSkipped {len(skipped)} item(s)."
        return CommandResult(success=True, message=message)

    _SKIP_DIRS = {"node_modules", "__pycache__", ".tox", "venv", ".venv", "dist", "build", ".mypy_cache"}

    def _expand_paths(self, path: Path) -> list[Path]:
        if not path.is_absolute():
            path = Path.cwd() / path
        path = path.resolve(strict=False)
        if path.is_file():
            return [path]
        if path.is_dir():
            results = []
            seen_realpaths: set[str] = set()
            for child in sorted(path.rglob("*")):
                try:
                    real = str(child.resolve())
                except OSError:
                    continue
                if real in seen_realpaths:
                    continue
                seen_realpaths.add(real)
                if child.is_symlink():
                    continue
                parts = child.relative_to(path).parts
                if any(part.startswith(".") or part in self._SKIP_DIRS for part in parts):
                    continue
                if child.is_file():
                    results.append(child)
                    if len(results) >= self.MAX_FILES:
                        break
            return results
        return [path]


class CompressCommand(BaseCommand):
    """Compress conversation context"""
    
    name = "compress"
    description = "Compress conversation context"
    aliases = ("compact",)
    category = "Context"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        agent = getattr(ctx.app, "agent", None)
        if agent is None:
            return CommandResult(success=False, message="Agent not initialized")
        context = getattr(agent, "context", None)
        client = getattr(agent, "model_client", None)
        if context is None or client is None:
            return CommandResult(success=False, message="Context or model client not available")
        
        current_tokens = context.count_rendered_tokens()
        max_tokens = ctx.app.settings.get_max_context_tokens()
        
        if current_tokens < max_tokens * 0.5:
            return CommandResult(
                success=True,
                message=f"Context usage is low ({current_tokens}/{max_tokens} tokens). Compression not needed."
            )
        
        try:
            settings = ctx.app.settings
            max_retries = getattr(getattr(settings, "agent", None), "compress_max_retries", 3)
            add_continue = getattr(getattr(settings, "agent", None), "compress_add_continue", True)
            summary = await context.auto_compress(
                client,
                max_retries=max_retries,
                add_continue_prompt=add_continue,
            )
            if not summary:
                return CommandResult(
                    success=True,
                    message="Nothing to compress (too few messages)."
                )
            
            new_tokens = context.count_rendered_tokens()
            saved = current_tokens - new_tokens
            
            return CommandResult(
                success=True,
                message=f"Context compressed. Saved ~{saved} tokens.\n\nSummary:\n{summary[:500]}{'...' if len(summary) > 500 else ''}"
            )
        except Exception as e:
            return CommandResult(
                success=False,
                message=f"Compression failed: {e}"
            )


class ModelCommand(BaseCommand):
    """Select or change the current model"""
    
    name = "model"
    description = "Select AI model"
    aliases = ("models",)
    category = "Model"
    argument_hint = "[model_id]"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        # If model ID provided as argument, use it directly
        if ctx.args:
            model_id = ctx.args[0]
            if hasattr(ctx.app, "set_current_model"):
                ctx.app.set_current_model(model_id)
            else:
                ctx.app.model_client.current_model = model_id
            return CommandResult(success=True, message=f"Model set to: {model_id}")

        if getattr(ctx.app, "command_ui", "") == "tui":
            return CommandResult(
                success=True,
                message="Select a model (use ↑↓ to navigate, Enter to select)",
                actions=[CommandAction(type="open_model_picker")],
            )

        # Non-TUI: list models from pre-selected pool first, fall back to API
        selected = self._collect_selected_models(ctx)
        if selected:
            lines = ["Selected models:"]
            for i, m in enumerate(selected, 1):
                lines.append(f"  {i}. {m}")
            lines.append("")
            lines.append("Use /model <model_id> to select a model")
            return CommandResult(success=True, message="\n".join(lines))

        # Fall back to fetching from API if no models pre-selected
        try:
            models = await ctx.app.model_client.list_models()
            if not models:
                return CommandResult(
                    success=True,
                    message="No models available. Use /auth to select models, or /model <model_id> to set manually."
                )

            lines = ["Available models (from API):"]
            for i, m in enumerate(models[:20], 1):
                lines.append(f"  {i}. {m.id}")

            lines.append("")
            lines.append("Use /model <model_id> to select a model")

            return CommandResult(success=True, message="\n".join(lines))
        except Exception as e:
            return CommandResult(
                success=True,
                message=f"Could not fetch models: {e}\nUse /model <model_id> to set manually."
            )

    @staticmethod
    def _collect_selected_models(ctx) -> list[str]:
        """Gather all selected model IDs from every enabled endpoint."""
        models: list[str] = []
        model_settings = getattr(ctx.app, "settings", None)
        if model_settings is not None:
            model_settings = getattr(model_settings, "model", None)
        if model_settings is None:
            return models
        endpoints = getattr(model_settings, "endpoints", [])
        multi = len(endpoints) > 1 or any(getattr(ep, "id", "default") != "default" for ep in endpoints)
        for ep in endpoints:
            if not getattr(ep, "enabled", True):
                continue
            for raw_id in getattr(ep, "selected_models", []):
                display = f"{ep.id}/{raw_id}" if multi else raw_id
                models.append(display)
        return models


class EndpointsCommand(BaseCommand):
    """Manage model API endpoints."""

    name = "endpoints"
    description = "Manage model API endpoints"
    aliases = ("endpoint",)
    category = "Model"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if getattr(ctx.app, "command_ui", "") == "tui":
            return CommandResult(
                success=True,
                message="Manage model endpoints",
                actions=[CommandAction(type="open_endpoint_manager")],
            )

        settings = getattr(ctx.app, "settings", None)
        endpoints = getattr(getattr(settings, "model", None), "endpoints", []) or []
        if not endpoints:
            return CommandResult(success=True, message="No endpoints configured. Use /auth to add one.")

        active_id = getattr(getattr(settings, "model", None), "current_endpoint", "")
        lines = ["Model endpoints:"]
        for endpoint in endpoints:
            marker = "*" if endpoint.id == active_id else " "
            status = "enabled" if endpoint.enabled else "disabled"
            lines.append(
                f"  {marker} {endpoint.id} ({endpoint.protocol}, {status}) - {endpoint.base_url}"
            )
        lines.append("")
        lines.append("TUI endpoint editing is available with /endpoints. In terminal mode, use /auth.")
        return CommandResult(success=True, message="\n".join(lines))


class AuthCommand(BaseCommand):
    """Configure API authentication"""
    
    name = "auth"
    description = "Configure API authentication (key, base URL, model)"
    category = "Model"
    
    def __init__(self):
        self._pending_state: dict = {}
        self._pending_models: dict = {}

    def _sync_active_endpoint(self, app) -> None:
        settings = app.settings
        model_settings = settings.model
        active_endpoint = None
        if callable(getattr(type(model_settings), "active_endpoint", None)):
            active_endpoint = model_settings.active_endpoint()
            if active_endpoint is None:
                active_endpoint = ModelEndpointSettings(
                    base_url=model_settings.base_url,
                    api_key=model_settings.api_key,
                    default_model=model_settings.current_model,
                )
                model_settings.endpoints = [active_endpoint]
                model_settings.current_endpoint = active_endpoint.id
            active_endpoint.base_url = model_settings.base_url
            active_endpoint.api_key = model_settings.api_key
            active_endpoint.enabled = True
            if model_settings.current_model:
                _endpoint_id, raw_model = model_settings.split_model_reference(
                    model_settings.current_model
                )
                active_endpoint.default_model = raw_model
            model_settings.sync_active_endpoint()

        sync_runtime = getattr(app, "sync_model_client_from_settings", None)
        if callable(sync_runtime):
            sync_runtime()
            return

        configure = getattr(app.model_client, "configure_endpoints", None)
        endpoints = getattr(model_settings, "endpoints", None)
        if callable(configure) and isinstance(endpoints, list):
            configure(
                endpoints,
                current_endpoint=getattr(model_settings, "current_endpoint", "default"),
            )
        app.model_client.api_key = model_settings.api_key
        app.model_client.base_url = str(model_settings.base_url).rstrip("/")
        app.model_client.current_model = getattr(model_settings, "current_model", "")
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        app = ctx.app
        session_id = id(app)

        if getattr(app, "command_ui", "") == "tui":
            return CommandResult(
                success=True,
                message="Configure model endpoint",
                actions=[CommandAction(type="open_endpoint_manager")],
            )
        
        # Check if we're in a multi-step flow
        state = self._pending_state.get(session_id)
        
        if state is None:
            # Start new auth flow
            self._pending_state[session_id] = "api_key"
            current_key = app.settings.model.api_key
            masked = self._mask_key(current_key) if current_key else "not set"
            return CommandResult(
                success=True,
                require_input=True,
                prompt=f"Enter API Key (current: {masked}):"
            )
        
        # Handle input based on current state
        user_input = ctx.raw_input
        settings = app.settings
        
        if state == "api_key":
            settings.model.api_key = user_input
            app.model_client.api_key = user_input
            self._sync_active_endpoint(app)
            self._pending_state[session_id] = "base_url"
            return CommandResult(
                success=True,
                require_input=True,
                prompt=f"Enter Base URL (current: {settings.model.base_url}):"
            )
        
        elif state == "base_url":
            settings.model.base_url = user_input.rstrip("/")
            app.model_client.base_url = settings.model.base_url
            self._sync_active_endpoint(app)
            self._pending_state[session_id] = "model"
            
            # Try to fetch models
            try:
                models = await app.model_client.list_models()
                lines = ["Select model:"]
                for i, m in enumerate(models[:10], 1):
                    lines.append(f"  {i}. {m.id}")
                lines.append("  Or enter model ID directly")
                self._pending_models[session_id] = [m.id for m in models]
                return CommandResult(
                    success=True,
                    require_input=True,
                    prompt="\n".join(lines)
                )
            except Exception:
                return CommandResult(
                    success=True,
                    require_input=True,
                    prompt="Enter model ID:"
                )

        elif state == "model":
            selected = user_input.strip()
            model_options = self._pending_models.pop(session_id, [])
            if selected.isdigit():
                index = int(selected) - 1
                if 0 <= index < len(model_options):
                    selected = model_options[index]

            app.set_current_model(selected)
            if session_id in self._pending_state:
                del self._pending_state[session_id]
            return CommandResult(success=True, message=f"Authentication configured for model: {selected}")
        
        return CommandResult(success=True, message="Auth configuration cancelled")
    
    def _mask_key(self, key: str) -> str:
        """Mask API key for display"""
        if len(key) <= 8:
            return "****"
        return key[:4] + "****" + key[-4:]


class ChatCommand(BaseCommand):
    """Manage conversation sessions"""
    
    name = "chat"
    description = "Manage conversation sessions (save, list, resume, delete)"
    category = "Session"
    argument_hint = "<save|list|resume|delete>"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            return CommandResult(
                success=True,
                message="Usage: /chat <save|list|resume|delete> [name]"
            )
        
        subcommand = ctx.args[0]
        
        sm = getattr(ctx.app, "session_manager", None)
        if sm is None:
            return CommandResult(
                success=True,
                message="Session manager not available in this mode."
            )
        
        if subcommand == "list":
            sessions = sm.list_sessions()
            if not sessions:
                return CommandResult(success=True, message="No saved sessions")
            
            lines = ["Saved sessions:"]
            for s in sessions:
                session_id = s["id"] if isinstance(s, dict) else s.id
                model = s.get("model", "") if isinstance(s, dict) else s.model
                title = s.get("title", "") if isinstance(s, dict) else getattr(s, "title", "")
                suffix = f" - {title}" if title else ""
                lines.append(f"  - {session_id} ({model}){suffix}")
            return CommandResult(success=True, message="\n".join(lines))
        
        elif subcommand == "save":
            name = ctx.args[1] if len(ctx.args) > 1 else None
            sm.save_session(title=name)
            return CommandResult(success=True, message=f"Session saved" + (f" as {name}" if name else ""))
        
        elif subcommand == "resume":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /chat resume <name>")
            name = ctx.args[1]
            resume = getattr(ctx.app, "resume_session", None)
            if resume and resume(name):
                return CommandResult(success=True, message=f"Session resumed: {name}")
            return CommandResult(success=False, message=f"Session not found: {name}")
        
        elif subcommand == "delete":
            if len(ctx.args) < 2:
                return CommandResult(success=True, message="Usage: /chat delete <name>")
            name = ctx.args[1]
            if sm.delete_session(name):
                return CommandResult(success=True, message=f"Session deleted: {name}")
            return CommandResult(success=False, message=f"Session not found: {name}")
        
        else:
            return CommandResult(
                success=True,
                message=f"Unknown subcommand: {subcommand}. Use save, list, resume, or delete."
            )


class NewCommand(BaseCommand):
    """Start a fresh conversation session."""

    name = "new"
    description = "Start a new conversation"
    category = "Session"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        ctx.app.action_clear_context()
        return CommandResult(success=True, message="Started a new conversation")


class ResumeCommand(BaseCommand):
    """Resume a saved conversation session."""

    name = "resume"
    description = "Resume a saved conversation"
    category = "Session"
    argument_hint = "<session_id>"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        if not ctx.args:
            sm = getattr(ctx.app, "session_manager", None)
            if sm is None:
                return CommandResult(success=True, message="Usage: /resume <session_id>")
            sessions = sm.list_sessions()
            if not sessions:
                return CommandResult(success=True, message="No saved sessions")
            lines = ["Saved sessions:"]
            for session in sessions:
                session_id = session["id"] if isinstance(session, dict) else session.id
                title = session.get("title", "") if isinstance(session, dict) else getattr(session, "title", "")
                suffix = f" - {title}" if title else ""
                lines.append(f"  - {session_id}{suffix}")
            lines.append("")
            lines.append("Use /resume <session_id> to continue.")
            return CommandResult(success=True, message="\n".join(lines))

        session_id = ctx.args[0]
        resume = getattr(ctx.app, "resume_session", None)
        if resume and resume(session_id):
            return CommandResult(success=True, message=f"Session resumed: {session_id}")
        return CommandResult(success=False, message=f"Session not found: {session_id}")


class CopyCommand(BaseCommand):
    """Copy the latest assistant response."""

    name = "copy"
    description = "Copy the latest assistant response"
    category = "Session"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        session_manager = getattr(ctx.app, "session_manager", None)
        latest = ""
        if session_manager is not None:
            session = session_manager.get_current_session()
            if session is not None:
                for message in reversed(session.messages):
                    if message.role == "assistant" and message.content:
                        latest = message.content
                        break
        if not latest:
            return CommandResult(success=False, message="No assistant response to copy")
        return CommandResult(
            success=True,
            message="Copied latest assistant response",
            actions=[CommandAction(type="copy_to_clipboard", payload={"text": latest})],
        )


class StatsCommand(BaseCommand):
    """Show context statistics"""

    name = "stats"
    description = "Show context usage statistics"
    category = "Context"

    def _collect_stats(self, app) -> dict:
        """Collect all context statistics"""
        return collect_stats_data(app)

    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the stats command"""
        stats_data = self._collect_stats(ctx.app)
        if hasattr(ctx.app, "push_screen"):
            from codeflow.tui.screens.stats import StatsScreen

            ctx.app.push_screen(StatsScreen(stats_data))
            return CommandResult(success=True, message="Opening stats...")

        basic = stats_data["basic"]
        messages = stats_data["messages"]
        lines = [
            "Session Statistics",
            f"  Model: {basic['model']}",
            f"  Context: {basic['total_tokens']} / {basic['max_tokens']}",
            f"  Files: {stats_data['layers']['project']['items']}",
            f"  Messages: {messages['total']} (user {messages['user']}, assistant {messages['assistant']}, tool {messages['tool']})",
        ]
        return CommandResult(success=True, message="\n".join(lines))


INIT_PROMPT = """Generate a file named AGENTS.md that serves as a contributor guide for this repository.
Your goal is to produce a clear, concise, and well-structured document with descriptive headings and actionable explanations for each section.
Follow the outline below, but adapt as needed — add sections if relevant, and omit those that do not apply to this project.

Document Requirements

- Title the document "Repository Guidelines".
- Use Markdown headings (#, ##, etc.) for structure.
- Keep the document concise. 200-400 words is optimal.
- Keep explanations short, direct, and specific to this repository.
- Provide examples where helpful (commands, directory paths, naming patterns).
- Maintain a professional, instructional tone.

Recommended Sections

Project Structure & Module Organization

- Outline the project structure, including where the source code, tests, and assets are located.

Build, Test, and Development Commands

- List key commands for building, testing, and running locally (e.g., npm test, make build).
- Briefly explain what each command does.

Coding Style & Naming Conventions

- Specify indentation rules, language-specific style preferences, and naming patterns.
- Include any formatting or linting tools used.

Testing Guidelines

- Identify testing frameworks and coverage requirements.
- State test naming conventions and how to run tests.

Commit & Pull Request Guidelines

- Summarize commit message conventions found in the project's Git history.
- Outline pull request requirements (descriptions, linked issues, screenshots, etc.).

(Optional) Add other sections if relevant, such as Security & Configuration Tips, Architecture Overview, or Agent-Specific Instructions."""


class InitCommand(BaseCommand):
    """Initialize project with AGENTS.md documentation"""
    
    name = "init"
    description = "Generate AGENTS.md and project documentation"
    category = "Workflow"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        agents_md_path = Path.cwd() / "AGENTS.md"
        
        if agents_md_path.exists():
            message = "AGENTS.md already exists. Running /init will regenerate it."
        else:
            message = ""
        
        return CommandResult(
            success=True,
            message=message,
            actions=[
                CommandAction(
                    type="start_agent_turn",
                    payload={
                        "prompt": INIT_PROMPT,
                        "allowed_tools": ["Read", "LS", "Glob", "Grep", "Write"],
                    },
                )
            ],
        )


class SettingsCommand(BaseCommand):
    """Open the settings configuration screen (TUI) or show settings key assignments."""

    name = "settings"
    description = "Configure all non-model settings"
    aliases = ("setting", "config", "prefs")
    category = "Settings"
    argument_hint = "[key=value]"

    async def execute(self, ctx: CommandContext) -> CommandResult:
        # If user provided key=value pairs, apply them directly
        if ctx.args:
            return await self._apply_settings(ctx)

        # TUI mode → open the SettingScreen
        if getattr(ctx.app, "command_ui", "") == "tui":
            return CommandResult(
                success=True,
                message="Opening settings...",
                actions=[
                    CommandAction(
                        type="open_settings_screen",
                        payload={},
                    )
                ],
            )

        # Non-TUI: show current settings summary
        return self._format_settings_summary(ctx)

    async def _apply_settings(self, ctx: CommandContext) -> CommandResult:
        """Parse key=value pairs and apply them to settings."""
        from codeflow.config.settings import save_settings

        applied: list[str] = []
        errors: list[str] = []
        settings = ctx.app.settings

        for arg in ctx.args:
            if "=" not in arg:
                errors.append(f"Invalid format: {arg} (expected key=value)")
                continue
            key, value = arg.split("=", 1)
            key = key.strip()
            value = value.strip()

            # Resolve nested key like agent.max_context_tokens
            parts = key.split(".")
            try:
                current = settings
                for part in parts[:-1]:
                    current = getattr(current, part)

                # Get the expected type
                field_info = type(current).model_fields.get(parts[-1])
                if field_info is None:
                    errors.append(f"Unknown setting: {key}")
                    continue

                field_type = field_info.annotation
                origin = getattr(field_type, "__origin__", None)

                # Unwrap Optional/Union (e.g. int | None -> int)
                if isinstance(field_type, types.UnionType):
                    non_none = [t for t in field_type.__args__ if t is not type(None)]
                    if len(non_none) == 1:
                        field_type = non_none[0]
                        origin = getattr(field_type, "__origin__", None)

                # Parse value
                if field_type is bool:
                    parsed = value.lower() in ("true", "1", "yes")
                elif origin is list or field_type is list:
                    parsed = [v.strip() for v in value.split(",") if v.strip()]
                elif field_type is int:
                    parsed = int(value)
                elif field_type is float:
                    parsed = float(value)
                else:
                    parsed = value

                setattr(current, parts[-1], parsed)
                applied.append(key)
            except Exception as exc:
                errors.append(f"{key}: {exc}")

        if applied:
            save_settings(settings)
            sync = getattr(ctx.app, "sync_settings", None)
            if callable(sync):
                sync()

        lines = []
        if applied:
            lines.append(f"Applied: {', '.join(applied)}")
        if errors:
            lines.append(f"Errors: {'; '.join(errors)}")

        return CommandResult(success=not errors, message="\n".join(lines) if lines else "No changes.")

    def _format_settings_summary(self, ctx: CommandContext) -> CommandResult:
        """Show a summary of current non-model settings."""
        settings = ctx.app.settings
        lines = ["Current Settings:", ""]

        sections = [
            ("Agent", settings.agent),
            ("Tools", settings.tools),
            ("UI", settings.ui),
            ("SubAgent", settings.subagent),
            ("Retry", settings.retry),
        ]

        for section_name, section_obj in sections:
            lines.append(f"[{section_name}]")
            for key in type(section_obj).model_fields:
                value = getattr(section_obj, key)
                if isinstance(value, BaseModel):
                    for sub_key, sub_value in value.model_dump().items():
                        lines.append(f"  {section_name.lower()}.{key}.{sub_key} = {sub_value}")
                else:
                    lines.append(f"  {section_name.lower()}.{key} = {value}")
            lines.append("")

        lines.append("[Agents]")
        agents = getattr(settings, "agents", None) or []
        if not agents:
            lines.append("  (no agent roles configured)")
        else:
            for idx, agent in enumerate(agents):
                name = getattr(agent, "name", f"agent-{idx}")
                max_turns = getattr(agent, "max_turns", 10)
                lines.append(f"  [{idx + 1}] {name} (max_turns={max_turns})")
        lines.append("")

        lines.append("In TUI mode, use /settings to open the interactive editor.")
        lines.append("Usage: /settings key=value  (e.g. /settings agent.max_context_tokens=32000)")

        return CommandResult(success=True, message="\n".join(lines))
