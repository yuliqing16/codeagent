"""Tool registry for managing available tools"""

from typing import Optional
from codeflow.tools.base import BaseTool


class ToolRegistry:
    """Registry for all available tools"""
    
    def __init__(self):
        self._tools: dict[str, BaseTool] = {}
    
    def register(self, tool: BaseTool):
        """Register a tool"""
        self._tools[tool.name] = tool
    
    def get(self, name: str) -> Optional[BaseTool]:
        """Get a tool by name"""
        return self._tools.get(name)
    
    def list_names(self) -> list[str]:
        """List all registered tool names"""
        return list(self._tools.keys())
    
    def to_openai_tools(self, allowed_names: Optional[set[str]] = None) -> list[dict]:
        """Convert tools to OpenAI format, optionally filtering by allowed names."""
        if allowed_names is None:
            return [tool.to_openai_spec() for tool in self._tools.values()]
        return [
            tool.to_openai_spec()
            for name, tool in self._tools.items()
            if name in allowed_names
        ]
