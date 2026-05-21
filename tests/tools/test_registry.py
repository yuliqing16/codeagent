import pytest
from codeflow.tools.base import BaseTool
from codeflow.tools.registry import ToolRegistry


class MockTool(BaseTool):
    name = "mock_tool"
    description = "A mock tool for testing"
    parameters = {
        "type": "object",
        "properties": {"input": {"type": "string"}},
        "required": ["input"]
    }
    
    async def execute(self, input: str) -> str:
        return f"processed: {input}"


def test_registry_register():
    registry = ToolRegistry()
    tool = MockTool()
    registry.register(tool)
    
    assert "mock_tool" in registry.list_names()
    assert registry.get("mock_tool") == tool


def test_registry_to_openai_tools():
    registry = ToolRegistry()
    registry.register(MockTool())
    
    tools = registry.to_openai_tools()
    assert len(tools) == 1
    assert tools[0]["type"] == "function"
    assert tools[0]["function"]["name"] == "mock_tool"


def test_tool_metadata_defaults_to_read_only_false_and_timeout():
    tool = MockTool()

    assert tool.read_only is False
    assert tool.mutates_files is False
    assert tool.default_timeout_ms is None
