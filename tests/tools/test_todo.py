"""Tests for TodoWrite tool"""

import pytest
from codeflow.tools.todo import TodoWriteTool
from codeflow.collaboration import todo_result_to_plan_markdown


@pytest.mark.asyncio
async def test_todo_write_basic():
    """Test basic todo list creation"""
    tool = TodoWriteTool()
    
    todos = [
        {"id": "1", "content": "Task 1", "status": "pending"},
        {"id": "2", "content": "Task 2", "status": "pending"},
    ]
    
    result = await tool.execute(todos=todos)
    
    assert "Task 1" in result
    assert "Task 2" in result
    assert "Updated Plan" in result
    assert "□ Task 1" in result
    assert "□ Task 2" in result


@pytest.mark.asyncio
async def test_todo_write_status_update():
    """Test updating todo status"""
    tool = TodoWriteTool()
    
    # Initial todos
    todos = [
        {"id": "1", "content": "Task 1", "status": "pending"},
        {"id": "2", "content": "Task 2", "status": "pending"},
    ]
    await tool.execute(todos=todos)
    
    # Update status
    updated_todos = [
        {"id": "1", "content": "Task 1", "status": "in_progress"},
        {"id": "2", "content": "Task 2", "status": "pending"},
    ]
    result = await tool.execute(todos=updated_todos)
    
    assert "□ Task 1" in result
    assert "□ Task 2" in result


@pytest.mark.asyncio
async def test_todo_write_completed():
    """Test marking todo as completed"""
    tool = TodoWriteTool()
    
    todos = [
        {"id": "1", "content": "Task 1", "status": "completed"},
    ]
    
    result = await tool.execute(todos=todos)
    
    assert "✔ Task 1" in result


@pytest.mark.asyncio
async def test_todo_write_clear():
    """Test clearing todo list"""
    tool = TodoWriteTool()
    
    # Add todos
    todos = [
        {"id": "1", "content": "Task 1", "status": "pending"},
    ]
    await tool.execute(todos=todos)
    
    # Clear todos
    result = await tool.execute(todos=[])
    
    assert "cleared" in result.lower()


@pytest.mark.asyncio
async def test_todo_write_invalid_status():
    """Test invalid status handling"""
    tool = TodoWriteTool()
    
    todos = [
        {"id": "1", "content": "Task 1", "status": "invalid"},
    ]
    
    result = await tool.execute(todos=todos)
    
    assert "Error" in result
    assert "Invalid status" in result


@pytest.mark.asyncio
async def test_todo_write_missing_fields():
    """Test missing required fields"""
    tool = TodoWriteTool()
    
    todos = [
        {"id": "1", "content": "Task 1"},  # Missing status
    ]
    
    result = await tool.execute(todos=todos)
    
    assert "Error" in result
    assert "Missing required fields" in result


@pytest.mark.asyncio
async def test_todo_write_get_todos():
    """Test getting todo list"""
    tool = TodoWriteTool()
    
    todos = [
        {"id": "1", "content": "Task 1", "status": "pending"},
        {"id": "2", "content": "Task 2", "status": "in_progress"},
    ]
    await tool.execute(todos=todos)
    
    stored_todos = tool.get_todos()
    
    assert len(stored_todos) == 2
    assert stored_todos[0].content == "Task 1"
    assert stored_todos[0].status == "pending"
    assert stored_todos[1].content == "Task 2"
    assert stored_todos[1].status == "in_progress"


@pytest.mark.asyncio
async def test_todo_write_clear_method():
    """Test clear method"""
    tool = TodoWriteTool()
    
    todos = [
        {"id": "1", "content": "Task 1", "status": "pending"},
    ]
    await tool.execute(todos=todos)
    
    tool.clear()
    
    assert len(tool.get_todos()) == 0


@pytest.mark.asyncio
async def test_todo_write_multiple_updates():
    """Test multiple todo updates"""
    tool = TodoWriteTool()
    
    # First update
    todos1 = [
        {"id": "1", "content": "Task 1", "status": "pending"},
        {"id": "2", "content": "Task 2", "status": "pending"},
    ]
    result1 = await tool.execute(todos=todos1)
    assert "Task 1" in result1
    assert "Task 2" in result1
    
    # Second update - mark first as in_progress
    todos2 = [
        {"id": "1", "content": "Task 1", "status": "in_progress"},
        {"id": "2", "content": "Task 2", "status": "pending"},
    ]
    result2 = await tool.execute(todos=todos2)
    assert "□ Task 1" in result2
    
    # Third update - mark first as completed, second as in_progress
    todos3 = [
        {"id": "1", "content": "Task 1", "status": "completed"},
        {"id": "2", "content": "Task 2", "status": "in_progress"},
    ]
    result3 = await tool.execute(todos=todos3)
    assert "✔ Task 1" in result3
    assert "□ Task 2" in result3


@pytest.mark.asyncio
async def test_todo_write_format_output():
    """Test output formatting"""
    tool = TodoWriteTool()
    
    todos = [
        {"id": "1", "content": "First task", "status": "pending"},
        {"id": "2", "content": "Second task", "status": "in_progress"},
        {"id": "3", "content": "Third task", "status": "completed"},
    ]
    
    result = await tool.execute(todos=todos)
    
    lines = result.split("\n")
    assert lines == [
        "Updated Plan",
        "  └ □ First task",
        "    □ Second task",
        "    ✔ Third task",
    ]


def test_todo_result_to_plan_markdown_preserves_codex_style_output():
    """TodoWrite output should already be suitable for the plan card."""
    todo_result = (
        "Updated Plan\n"
        "  └ ✔ 补 parser/REPL/trace 的失败回归测试\n"
        "    □ 运行 targeted tests、warning build、完整 ctest"
    )

    assert todo_result_to_plan_markdown(todo_result) == todo_result


def test_todo_result_to_plan_markdown_converts_legacy_tool_output():
    """Plan fallback remains compatible with existing saved old-format output."""
    todo_result = (
        "✓ [1] 完成前置调研 (completed)\n"
        "○ [2] 运行验证 (pending)"
    )

    assert todo_result_to_plan_markdown(todo_result) == (
        "Updated Plan\n"
        "  └ ✔ 完成前置调研\n"
        "    □ 运行验证"
    )


def test_todo_result_to_plan_markdown_handles_cleared_list():
    """Clearing todos should render an empty plan instead of a fake task."""
    assert todo_result_to_plan_markdown("Todo list cleared.") == "Updated Plan"
