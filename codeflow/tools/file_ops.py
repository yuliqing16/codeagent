"""File operation tools"""

from pathlib import Path
from typing import Optional
from codeflow.tools.base import BaseTool


class ReadTool(BaseTool):
    """Reads a file from the local filesystem"""
    
    name = "Read"
    description = """Reads a file from the local filesystem.

Usage:
- The file_path parameter must be an absolute path, not a relative path
- By default, it reads up to 2000 lines starting from the beginning of the file
- You can optionally specify a line offset and limit (especially handy for long files)
- Any lines longer than 2000 characters will be truncated
- Results are returned using cat -n format, with line numbers starting at 1
- You have the capability to call multiple tools in a single response"""
    
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The absolute path to the file to read"
            },
            "offset": {
                "type": "number",
                "description": "The line number to start reading from. Only provide if the file is too large to read at once"
            },
            "limit": {
                "type": "number",
                "description": "The number of lines to read. Only provide if the file is too large to read at once."
            }
        },
        "required": ["file_path"],
        "additionalProperties": False
    }
    
    async def execute(
        self,
        file_path: str,
        offset: Optional[int] = None,
        limit: Optional[int] = None
    ) -> str:
        try:
            path = Path(file_path)
            if not path.exists():
                return f"Error: File not found: {file_path}"
            
            content = path.read_text()
            lines = content.splitlines()
            
            if offset is not None:
                lines = lines[offset:]
            if limit is not None:
                lines = lines[:limit]
            
            # Format with line numbers (cat -n format)
            result = []
            for i, line in enumerate(lines, start=1):
                # Truncate long lines
                if len(line) > 2000:
                    line = line[:2000] + "... (truncated)"
                result.append(f"{i:6d}\t{line}")
            
            return "\n".join(result)
        except Exception as e:
            return f"Error reading file: {str(e)}"


# Legacy alias
FileReadTool = ReadTool


class WriteTool(BaseTool):
    """Writes a file to the local filesystem"""
    
    name = "Write"
    description = """Writes a file to the local filesystem.

Usage:
- This tool will overwrite the existing file if there is one at the provided path.
- If this is an existing file, you MUST use the Read tool first to read the file's contents. This tool will fail if you did not read the file first.
- ALWAYS prefer editing existing files in the codebase. NEVER write new files unless explicitly required.
- NEVER proactively create documentation files (*.md) or README files. Only create documentation files if explicitly requested by the User.
- Only use emojis if the user explicitly requests it."""
    
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "The absolute path to the file to write (must be absolute, not relative)"
            },
            "content": {
                "type": "string",
                "description": "The content to write to the file"
            }
        },
        "required": ["file_path", "content"],
        "additionalProperties": False
    }
    
    async def execute(self, file_path: str, content: str) -> str:
        try:
            path = Path(file_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            return f"Success: Wrote {len(content)} characters to {file_path}"
        except Exception as e:
            return f"Error writing file: {str(e)}"


# Legacy alias
FileWriteTool = WriteTool


class LSTool(BaseTool):
    """Lists files and directories in a given path"""
    
    name = "LS"
    description = """Lists files and directories in a given path. The path parameter must be an absolute path, not a relative path. You can optionally provide an array of glob patterns to ignore with the ignore parameter."""
    
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The absolute path to the directory to list (must be absolute, not relative)"
            },
            "ignore": {
                "type": "array",
                "items": {
                    "type": "string"
                },
                "description": "List of glob patterns to ignore"
            }
        },
        "required": ["path"],
        "additionalProperties": False
    }
    
    async def execute(self, path: str, ignore: Optional[list[str]] = None) -> str:
        try:
            dir_path = Path(path)
            if not dir_path.exists():
                return f"Error: Directory not found: {path}"
            if not dir_path.is_dir():
                return f"Error: Not a directory: {path}"
            
            items = []
            for item in sorted(dir_path.iterdir()):
                # Check if item should be ignored
                should_ignore = False
                if ignore:
                    for pattern in ignore:
                        if item.match(pattern):
                            should_ignore = True
                            break
                
                if not should_ignore:
                    prefix = "📁 " if item.is_dir() else "📄 "
                    items.append(f"{prefix}{item.name}")
            
            return "\n".join(items) if items else "(empty directory)"
        except Exception as e:
            return f"Error listing directory: {str(e)}"


class FileListTool(BaseTool):
    """List directory contents (legacy)"""
    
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
