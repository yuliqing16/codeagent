"""Todo list management tool for optional task tracking."""

from dataclasses import dataclass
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
    description = """Create or replace an optional task list for the current coding session.

Use this tool when a request is complex enough that explicit progress tracking materially helps, or when the user asks for a plan/todo list. Skip it for straightforward one-step work.

Task states:
- pending: task not started
- in_progress: task currently being worked on
- completed: task finished

Keep todos specific and update them only when the visible task state changes. Do not mark work completed until it is actually done."""
    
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
