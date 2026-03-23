"""Search tools for file pattern matching and content search"""

import glob
import os
import re
from pathlib import Path
from typing import Optional
from codeflow.tools.base import BaseTool


class GlobTool(BaseTool):
    """Fast file pattern matching tool"""
    
    name = "Glob"
    description = """- Fast file pattern matching tool that works with any codebase size
- Supports glob patterns like "**/*.py" or "src/**/*.py"
- Returns matching file paths sorted by modification time
- Use this tool when you need to find files by name patterns
- You have the capability to call multiple tools in a single response"""
    
    parameters = {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": "The glob pattern to match files against"
            },
            "path": {
                "type": "string",
                "description": "The directory to search in. If not specified, the current working directory will be used."
            }
        },
        "required": ["pattern"],
        "additionalProperties": False
    }
    
    async def execute(self, pattern: str, path: Optional[str] = None) -> str:
        try:
            search_path = path or os.getcwd()
            
            # Use glob to find matching files
            full_pattern = os.path.join(search_path, pattern)
            matches = glob.glob(full_pattern, recursive=True)
            
            # Also try without recursive if no ** in pattern
            if "**" not in pattern:
                matches.extend(glob.glob(full_pattern))
            
            # Remove duplicates and sort by modification time
            matches = list(set(matches))
            matches.sort(key=lambda x: os.path.getmtime(x) if os.path.exists(x) else 0, reverse=True)
            
            if not matches:
                return f"No files found matching pattern: {pattern}"
            
            # Format output
            result = []
            for match in matches:
                # Make path relative to search_path if possible
                try:
                    rel_path = os.path.relpath(match, search_path)
                    result.append(rel_path)
                except ValueError:
                    result.append(match)
            
            return "\n".join(result)
            
        except Exception as e:
            return f"Error executing glob search: {str(e)}"


class GrepTool(BaseTool):
    """Powerful search tool for finding patterns in file contents"""
    
    name = "Grep"
    description = """A powerful search tool for finding patterns in file contents

Usage:
  - Supports full regex syntax (e.g., "log.*Error", "def\\s+\\w+")
  - Filter files with glob parameter (e.g., "*.py", "**/*.py")
  - Output modes: "content" shows matching lines, "files_with_matches" shows only file paths (default), "count" shows match counts
  - Pattern syntax: literal braces need escaping

Common Python patterns:
- Function definitions: def\\s+\\w+
- Class definitions: class\\s+\\w+
- Imports: ^import\\s+|^from\\s+
- Method calls: \\.\\w+\\("""
    
    parameters = {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": "The regular expression pattern to search for in file contents"
            },
            "path": {
                "type": "string",
                "description": "File or directory to search in. Defaults to current working directory."
            },
            "glob": {
                "type": "string",
                "description": "Glob pattern to filter files (e.g. \"*.py\", \"*.{py,pyx}\")"
            },
            "output_mode": {
                "type": "string",
                "enum": ["content", "files_with_matches", "count"],
                "description": "Output mode: \"content\" shows matching lines, \"files_with_matches\" shows file paths, \"count\" shows match counts. Defaults to \"files_with_matches\"."
            },
            "context_lines": {
                "type": "number",
                "description": "Number of lines to show before and after each match. Requires output_mode: \"content\"."
            },
            "line_numbers": {
                "type": "boolean",
                "description": "Show line numbers in output. Requires output_mode: \"content\"."
            },
            "case_insensitive": {
                "type": "boolean",
                "description": "Case insensitive search"
            },
            "head_limit": {
                "type": "number",
                "description": "Limit output to first N lines/entries"
            }
        },
        "required": ["pattern"],
        "additionalProperties": False
    }
    
    async def execute(
        self,
        pattern: str,
        path: Optional[str] = None,
        glob: Optional[str] = None,
        output_mode: str = "files_with_matches",
        context_lines: Optional[int] = None,
        line_numbers: Optional[bool] = None,
        case_insensitive: Optional[bool] = None,
        head_limit: Optional[int] = None
    ) -> str:
        try:
            search_path = path or os.getcwd()
            
            # Compile regex pattern
            flags = re.IGNORECASE if case_insensitive else 0
            try:
                regex = re.compile(pattern, flags)
            except re.error as e:
                return f"Error: Invalid regex pattern: {str(e)}"
            
            # Find files to search
            if os.path.isfile(search_path):
                files_to_search = [search_path]
            else:
                if glob:
                    # Use glob pattern to filter files
                    import glob as glob_module
                    full_glob_pattern = os.path.join(search_path, glob)
                    files_to_search = glob_module.glob(full_glob_pattern, recursive=True)
                else:
                    # Search all files
                    files_to_search = []
                    for root, dirs, files in os.walk(search_path):
                        # Skip hidden directories
                        dirs[:] = [d for d in dirs if not d.startswith('.')]
                        for file in files:
                            if not file.startswith('.'):
                                files_to_search.append(os.path.join(root, file))
            
            # Search files
            results = []
            match_count = 0
            
            for file_path in files_to_search:
                try:
                    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                        lines = f.readlines()
                    
                    file_matches = []
                    for line_num, line in enumerate(lines, 1):
                        if regex.search(line):
                            file_matches.append((line_num, line.rstrip()))
                    
                    if file_matches:
                        match_count += len(file_matches)
                        
                        if output_mode == "files_with_matches":
                            rel_path = os.path.relpath(file_path, search_path)
                            results.append(rel_path)
                        
                        elif output_mode == "count":
                            rel_path = os.path.relpath(file_path, search_path)
                            results.append(f"{rel_path}:{len(file_matches)}")
                        
                        elif output_mode == "content":
                            rel_path = os.path.relpath(file_path, search_path)
                            
                            for line_num, line in file_matches:
                                if line_numbers:
                                    results.append(f"{rel_path}:{line_num}:{line}")
                                else:
                                    results.append(f"{rel_path}:{line}")
                                
                                # Add context lines if requested
                                if context_lines:
                                    start = max(0, line_num - context_lines - 1)
                                    end = min(len(lines), line_num + context_lines)
                                    for ctx_line_num in range(start, end):
                                        if ctx_line_num != line_num - 1:  # Skip the match line
                                            ctx_line = lines[ctx_line_num].rstrip()
                                            if line_numbers:
                                                results.append(f"{rel_path}:{ctx_line_num + 1}-{ctx_line}")
                                            else:
                                                results.append(f"{rel_path}-{ctx_line}")
                
                except (IOError, OSError):
                    # Skip files that can't be read
                    continue
            
            # Apply head limit
            if head_limit and len(results) > head_limit:
                results = results[:head_limit]
            
            if not results:
                return f"No matches found for pattern: {pattern}"
            
            return "\n".join(results)
            
        except Exception as e:
            return f"Error executing grep search: {str(e)}"