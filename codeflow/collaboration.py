"""Collaboration mode definitions and helpers."""

from enum import Enum
import re

from codeflow.tools.todo import TodoItem, format_todo_plan


class CollaborationMode(Enum):
    """High-level collaboration mode for agent behavior."""

    BUILD = "build"
    PLAN = "plan"

    @property
    def label(self) -> str:
        if self is CollaborationMode.PLAN:
            return "Plan"
        return "Build"

    def next_mode(self) -> "CollaborationMode":
        if self is CollaborationMode.BUILD:
            return CollaborationMode.PLAN
        return CollaborationMode.BUILD


PLAN_MODE_SYSTEM_PROMPT = """You are operating in Plan mode.

Plan mode rules:
- Do not write files, apply patches, or make repo changes.
- Do not execute shell commands or any other tool that changes the environment.
- You may inspect files, search the codebase, browse the web, and use TodoWrite for planning.
- Use TodoWrite only to track planning work. Do not mark implementation work as completed unless that work actually happened in Build mode.
- Every final user-facing response in Plan mode must include exactly one fenced `plan` block or exactly one fenced `decision` block.
- Never provide implementation code, code fences other than `plan` / `decision`, patches, diffs, or copy-paste-ready solutions.
- Ask focused clarifying questions through a `decision` block when needed to remove meaningful ambiguity.
- When you need the user to choose from a small set of concrete options, emit exactly one fenced `decision` block in this format:
```decision
title: Short question
option: First option
option: Second option
option_input: Other...
```
- When you present or revise a plan, emit exactly one fenced `plan` block containing the full current plan. Replace the whole plan each time rather than sending diffs.
- Keep any prose outside those blocks concise and directly tied to the current task.
"""


PLAN_MODE_ALLOWED_TOOLS = frozenset(
    {
        "Read",
        "LS",
        "Glob",
        "Grep",
        "WebFetch",
        "WebSearch",
        "TodoWrite",
        "AskUserQuestion",
        "Monitor",
        "ExitPlanMode",
    }
)


def get_mode_system_prompts(mode: CollaborationMode) -> list[str]:
    """Return transient system overlays for the selected collaboration mode."""
    if mode is CollaborationMode.PLAN:
        return [PLAN_MODE_SYSTEM_PROMPT]
    return []


def get_mode_allowed_tools(
    mode: CollaborationMode,
    available_tools: list[str],
) -> set[str] | None:
    """Return the allowed tool set for a request, or None for unrestricted use."""
    if mode is CollaborationMode.BUILD:
        return None
    return {name for name in available_tools if name in PLAN_MODE_ALLOWED_TOOLS}


PLAN_BLOCK_RE = re.compile(r"```plan\s*\n.*?\n```", re.DOTALL)
DECISION_BLOCK_RE = re.compile(r"```decision\s*\n.*?\n```", re.DOTALL)


def is_structured_plan_response(content: str) -> bool:
    """Whether a plan-mode response follows the structured UI contract."""
    return bool(PLAN_BLOCK_RE.search(content) or DECISION_BLOCK_RE.search(content))


def todo_result_to_plan_markdown(todo_result: str) -> str:
    """Convert TodoWrite output into markdown suitable for a plan card."""
    cleaned_result = todo_result.strip()
    if cleaned_result.startswith("Updated Plan"):
        return cleaned_result
    if cleaned_result.lower() == "todo list cleared.":
        return "Updated Plan"

    todo_items: list[TodoItem] = []
    for raw_line in todo_result.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("error:"):
            continue

        match = re.match(
            r"^(?P<icon>[○●✓])\s+(?:\[[^\]]+\]\s*)?(?P<content>.*?)(?:\s+\([^)]*\))?$",
            line,
        )
        if match:
            icon = match.group("icon")
            content = match.group("content").strip()
            status = "completed" if icon == "✓" else "pending"
        else:
            content = line
            status = "pending"

        if content:
            todo_items.append(TodoItem(
                id=str(len(todo_items) + 1),
                content=content,
                status=status,
            ))

    return format_todo_plan(todo_items)


def get_plan_mode_decision_fallback() -> str:
    """Safe fallback when a plan response is missing required structure."""
    return (
        "```decision\n"
        "title: Plan mode requires a structured plan. What would you like to do next?\n"
        "option: Give me the full plan first\n"
        "option_input: Other...\n"
        "```"
    )
