"""Tests for AskUserQuestion tool"""

import asyncio
import pytest
from codeflow.tools.question import AskUserQuestionTool


@pytest.mark.asyncio
async def test_question_tool_with_callback():
    async def callback(questions):
        return [{"answers": ["Option A"]}]

    tool = AskUserQuestionTool(on_user_question=callback)
    result = await tool.execute(
        questions=[{"question": "Which option?", "header": "Choice", "options": [{"label": "Option A"}, {"label": "Option B"}]}]
    )
    assert "Option A" in result


@pytest.mark.asyncio
async def test_question_tool_without_callback():
    tool = AskUserQuestionTool()
    result = await tool.execute(
        questions=[{"question": "Which option?", "header": "Choice", "options": [{"label": "Option A"}]}]
    )
    assert "Question" in result or "option" in result


@pytest.mark.asyncio
async def test_question_tool_validates_required_fields():
    tool = AskUserQuestionTool()
    result = await tool.execute(questions=[{"header": "Choice"}])
    assert "Error" in result


@pytest.mark.asyncio
async def test_question_tool_timeout():
    async def slow_callback(questions):
        await asyncio.sleep(600)

    tool = AskUserQuestionTool(on_user_question=slow_callback)
    result = await tool.execute(
        questions=[{"question": "Which?", "header": "Choice"}],
        timeout_seconds=0,
    )
    assert "not respond" in result or "timeout" in result


def test_question_tool_openai_spec():
    tool = AskUserQuestionTool()
    spec = tool.to_openai_spec()
    assert spec["function"]["name"] == "AskUserQuestion"
    assert "questions" in spec["function"]["parameters"]["required"]
