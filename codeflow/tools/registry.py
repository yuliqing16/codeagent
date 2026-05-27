"""Tool registry for managing available tools

Tools are sorted by name when converted to OpenAI format to ensure
deterministic ordering.  This is critical for KV-cache / prefix-cache
stability: if tool definitions appear in a different order across
requests, the entire cached prefix is invalidated.
"""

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
        """List all registered tool names in sorted order for determinism."""
        return sorted(self._tools.keys())
    
    def to_openai_tools(self, allowed_names: Optional[set[str]] = None) -> list[dict]:
        """Convert tools to OpenAI format, optionally filtering by allowed names.

        Tools are sorted by name for deterministic ordering, which is
        essential for KV-cache / prefix-cache stability.
        """
        if allowed_names is None:
            return [
                tool.to_openai_spec()
                for name in sorted(self._tools.keys())
                for tool in [self._tools[name]]
            ]
        # Filter then sort for deterministic ordering
        filtered = [
            (name, tool)
            for name, tool in self._tools.items()
            if name in allowed_names
        ]
        return [tool.to_openai_spec() for name, tool in sorted(filtered)]
