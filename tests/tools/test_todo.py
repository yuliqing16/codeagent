"""Tests for TodoWrite tool"""

import pytest
from codeflow.tools.todo import TodoWriteTool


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
    assert "pending" in result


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
    
    assert "in_progress" in result
    assert "●" in result  # in_progress icon


@pytest.mark.asyncio
async def test_todo_write_completed():
    """Test marking todo as completed"""
    tool = TodoWriteTool()
    
    todos = [
        {"id": "1", "content": "Task 1", "status": "completed"},
    ]
    
    result = await tool.execute(todos=todos)
    
    assert "completed" in result
    assert "✓" in result  # completed icon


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
    assert "in_progress" in result2
    
    # Third update - mark first as completed, second as in_progress
    todos3 = [
        {"id": "1", "content": "Task 1", "status": "completed"},
        {"id": "2", "content": "Task 2", "status": "in_progress"},
    ]
    result3 = await tool.execute(todos=todos3)
    assert "✓" in result3
    assert "●" in result3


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
    assert len(lines) == 3
    assert "○" in lines[0]  # pending
    assert "●" in lines[1]  # in_progress
    assert "✓" in lines[2]  # completed