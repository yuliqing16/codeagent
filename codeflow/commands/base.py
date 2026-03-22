"""Base classes for slash commands"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from codeflow.tui.app import CodeFlowApp


@dataclass
class CommandContext:
    """Context for command execution"""
    app: "CodeFlowApp"
    args: list[str]
    raw_input: str


@dataclass
class CommandResult:
    """Result of command execution"""
    success: bool
    message: str = ""
    require_input: bool = False
    prompt: str = ""


class BaseCommand(ABC):
    """Base class for all slash commands"""
    
    name: str
    description: str
    
    @abstractmethod
    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the command"""
        pass
    
    def get_help(self) -> str:
        """Get help text for this command"""
        return f"/{self.name} - {self.description}"
