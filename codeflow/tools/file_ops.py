"""File operation tools"""

from pathlib import Path
from codeflow.tools.base import BaseTool


class FileReadTool(BaseTool):
    """Read file contents"""
    
    name = "file_read"
    description = "Read and return the content of a specified file"
    parameters = {
        "type": "object",
        "properties": {
            "absolute_path": {
                "type": "string",
                "description": "The absolute path to the file to read"
            },
            "offset": {
                "type": "integer",
                "description": "Optional: Line number to start reading from"
            },
            "limit": {
                "type": "integer",
                "description": "Optional: Maximum number of lines to read"
            }
        },
        "required": ["absolute_path"]
    }
    
    async def execute(
        self,
        absolute_path: str,
        offset: int = None,
        limit: int = None
    ) -> str:
        try:
            path = Path(absolute_path)
            if not path.exists():
                return f"Error: File not found: {absolute_path}"
            
            content = path.read_text()
            lines = content.splitlines()
            
            if offset is not None:
                lines = lines[offset:]
            if limit is not None:
                lines = lines[:limit]
            
            return "\n".join(lines)
        except Exception as e:
            return f"Error reading file: {str(e)}"


class FileWriteTool(BaseTool):
    """Write content to a file"""
    
    name = "file_write"
    description = "Write content to a specified file"
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The absolute path to the file to write"
            },
            "content": {
                "type": "string",
                "description": "The content to write to the file"
            }
        },
        "required": ["file_path", "content"]
    }
    
    async def execute(self, file_path: str, content: str) -> str:
        try:
            path = Path(file_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            return f"Success: Wrote {len(content)} characters to {file_path}"
        except Exception as e:
            return f"Error writing file: {str(e)}"


class FileListTool(BaseTool):
    """List directory contents"""
    
    name = "list_directory"
    description = "List files and directories in a path"
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The absolute path to the directory to list"
            }
        },
        "required": ["path"]
    }
    
    async def execute(self, path: str) -> str:
        try:
            dir_path = Path(path)
            if not dir_path.exists():
                return f"Error: Directory not found: {path}"
            if not dir_path.is_dir():
                return f"Error: Not a directory: {path}"
            
            items = []
            for item in sorted(dir_path.iterdir()):
                prefix = "📁 " if item.is_dir() else "📄 "
                items.append(f"{prefix}{item.name}")
            return "\n".join(items) if items else "(empty directory)"
        except Exception as e:
            return f"Error listing directory: {str(e)}"
