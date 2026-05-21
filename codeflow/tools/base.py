"""Base tool interface"""

from abc import ABC, abstractmethod
from typing import Any


class BaseTool(ABC):
    """Base class for all tools"""
    
    name: str
    description: str
    parameters: dict  # JSON Schema
    read_only: bool = False
    mutates_files: bool = False
    runs_process: bool = False
    default_timeout_ms: int | None = None
    
    @abstractmethod
    async def execute(self, **kwargs) -> str:
        """Execute the tool and return result"""
        pass
    
    def to_openai_spec(self) -> dict:
        """Convert to OpenAI tool specification"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters
            }
        }
