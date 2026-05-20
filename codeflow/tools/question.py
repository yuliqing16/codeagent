from __future__ import annotations

import asyncio
from typing import Callable, Optional
from codeflow.tools.base import BaseTool


class AskUserQuestionTool(BaseTool):
    name = "AskUserQuestion"
    description = (
        "Asks the user one or more questions to gather requirements, "
        "clarify ambiguity, or get decisions. Each question can include "
        "multiple-choice options. Use when you need to clarify intent, "
        "choose between approaches, or confirm before destructive actions."
    )

    parameters = {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "question": {
                            "type": "string",
                        },
                        "header": {
                            "type": "string",
                            "maxLength": 30,
                        },
                        "options": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": {
                                        "type": "string",
                                    },
                                    "description": {
                                        "type": "string",
                                    },
                                },
                                "required": ["label"],
                                "additionalProperties": False,
                            },
                        },
                        "multiple": {
                            "type": "boolean",
                        },
                    },
                    "required": ["question", "header"],
                    "additionalProperties": False,
                },
                "description": "List of questions to ask the user",
            },
            "timeout_seconds": {
                "type": "number",
                "description": "Timeout in seconds, default 300",
            },
        },
        "required": ["questions"],
        "additionalProperties": False,
    }

    def __init__(self, on_user_question: Optional[Callable] = None):
        self._on_user_question = on_user_question

    async def execute(self, questions: list[dict], timeout_seconds: int = 300) -> str:
        for q in questions:
            if "question" not in q or "header" not in q:
                return f"Error: each question must have 'question' and 'header' fields, got: {q}"

        if self._on_user_question is not None:
            try:
                result = await asyncio.wait_for(
                    self._on_user_question(questions),
                    timeout=timeout_seconds,
                )
                if isinstance(result, list):
                    answers = []
                    for item in result:
                        if isinstance(item, dict) and "answers" in item:
                            answers.extend(item["answers"])
                        elif isinstance(item, str):
                            answers.append(item)
                    if answers:
                        return f"User selected: {', '.join(str(a) for a in answers)}"
                    return "User did not respond"
                return "User did not respond"
            except asyncio.TimeoutError:
                return "User did not respond within the timeout period"

        formatted_parts = []
        for i, q in enumerate(questions, 1):
            header = q.get("header", "")
            question_text = q.get("question", "")
            part = f"{i}. [{header}] {question_text}"
            options = q.get("options", [])
            if options:
                for j, opt in enumerate(options, 1):
                    label = opt.get("label", "")
                    desc = opt.get("description", "")
                    if desc:
                        part += f"\n   {j}. {label} - {desc}"
                    else:
                        part += f"\n   {j}. {label}"
            formatted_parts.append(part)

        return "Questions for user:\n\n" + "\n\n".join(formatted_parts)
