"""Todo list management tool for task tracking"""

from typing import Optional
from dataclasses import dataclass, field
from codeflow.tools.base import BaseTool


@dataclass
class TodoItem:
    """A single todo item"""
    id: str
    content: str
    status: str  # pending, in_progress, completed


def format_todo_plan(todos: list[TodoItem]) -> str:
    """Format todo items in a compact Codex-style plan list."""
    lines = ["Updated Plan"]
    for index, item in enumerate(todos):
        branch = "  └ " if index == 0 else "    "
        status_icon = "✔" if item.status == "completed" else "□"
        lines.append(f"{branch}{status_icon} {item.content}")
    return "\n".join(lines)


class TodoWriteTool(BaseTool):
    """Create and manage a structured task list"""
    
    name = "TodoWrite"
    read_only = True
    description = """Use this tool to create and manage a structured task list for your current coding session. This helps you track progress, organize complex tasks, and demonstrate thoroughness to the user.
It also helps the user understand the progress of the task and overall progress of their requests.

## When to Use This Tool
Use this tool proactively in these scenarios:

1. Complex multi-step tasks - When a task requires 3 or more distinct steps or actions
2. Non-trivial and complex tasks - Tasks that require careful planning or multiple operations
3. User explicitly requests todo list - When the user directly asks you to use the todo list
4. User provides multiple tasks - When users provide a list of things to be done (numbered or comma-separated)
5. After receiving new instructions - Immediately capture user requirements as todos
6. When you start working on a task - Mark it as in_progress BEFORE beginning work. Ideally you should only have one todo as in_progress at a time
7. After completing a task - Mark it as completed and add any new follow-up tasks discovered during implementation

## When NOT to Use This Tool

Skip using this tool when:
1. There is only a single, straightforward task
2. The task is trivial and tracking it provides no organizational benefit
3. The task can be completed in less than 3 trivial steps
4. The task is purely conversational or informational

NOTE that you should not use this tool if there is only one trivial task to do. In this case you are better off just doing the task directly.

## Task States and Management

1. **Task States**: Use these states to track progress:
   - pending: Task not yet started
   - in_progress: Currently working on (limit to ONE task at a time)
   - completed: Task finished successfully

2. **Task Management**:
   - Update task status in real-time as you work
   - Mark tasks complete IMMEDIATELY after finishing (don't batch completions)
   - Only have ONE task in_progress at any time
   - Complete current tasks before starting new ones
   - Remove tasks that are no longer relevant from the list entirely

3. **Task Completion Requirements**:
   - ONLY mark a task as completed when you have FULLY accomplished it
   - If you encounter errors, blockers, or cannot finish, keep the task as in_progress
   - When blocked, create a new task describing what needs to be resolved
   - Never mark a task as completed if:
     - Tests are failing
     - Implementation is partial
     - You encountered unresolved errors
     - You couldn't find necessary files or dependencies

4. **Task Breakdown**:
   - Create specific, actionable items
   - Break complex tasks into smaller, manageable steps
   - Use clear, descriptive task names

When in doubt, use this tool. Being proactive with task management demonstrates attentiveness and ensures you complete all requirements successfully.
"""
    
    parameters = {
        "type": "object",
        "properties": {
            "todos": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "content": {
                            "type": "string",
                            "minLength": 1
                        },
                        "status": {
                            "type": "string",
                            "enum": ["pending", "in_progress", "completed"]
                        },
                        "id": {
                            "type": "string"
                        }
                    },
                    "required": ["content", "status", "id"],
                    "additionalProperties": False
                },
                "description": "The updated todo list"
            }
        },
        "required": ["todos"],
        "additionalProperties": False
    }
    
    def __init__(self):
        self._todos: list[TodoItem] = []
    
    async def execute(self, todos: list[dict]) -> str:
        """Execute todo update"""
        try:
            new_todos = []
            seen_ids = set()
            for item in todos:
                if not isinstance(item, dict):
                    return f"Error: Invalid todo item format: {item}"

                content = item.get("content")
                status = item.get("status")
                item_id = item.get("id")

                if not content or not status or not item_id:
                    return f"Error: Missing required fields in todo item: {item}"

                if status not in ["pending", "in_progress", "completed"]:
                    return f"Error: Invalid status '{status}'. Must be one of: pending, in_progress, completed"

                if item_id in seen_ids:
                    return f"Error: Duplicate todo ID: {item_id}"
                seen_ids.add(item_id)

                new_todos.append(TodoItem(
                    id=item_id,
                    content=content,
                    status=status
                ))
            
            # Update internal state
            self._todos = new_todos
            
            if not self._todos:
                return "Todo list cleared."

            return format_todo_plan(self._todos)
        
        except Exception as e:
            return f"Error updating todo list: {str(e)}"
    
    def get_todos(self) -> list[TodoItem]:
        """Get current todo list"""
        return self._todos.copy()
    
    def clear(self):
        """Clear all todos"""
        self._todos.clear()
