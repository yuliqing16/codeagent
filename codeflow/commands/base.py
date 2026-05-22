"""Base classes for slash commands."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from codeflow.tui.app import CodeFlowApp


@dataclass(frozen=True)
class CommandSpec:
    """Discoverable metadata for a slash command."""

    name: str
    description: str
    aliases: tuple[str, ...] = ()
    category: str = "General"
    usage: str = ""
    argument_hint: str = ""
    source: str = "builtin"
    run_policy: str = "immediate"


@dataclass
class CommandAction:
    """Structured UI/runtime action emitted by a command."""

    type: str
    payload: dict[str, Any] | None = None


@dataclass
class CommandContext:
    """Context for command execution"""
    app: "CodeFlowApp"
    args: list[str]
    raw_input: str
    command_name: str = ""
    input_name: str = ""

    @property
    def args_text(self) -> str:
        return " ".join(self.args)


@dataclass
class CommandResult:
    """Result of command execution"""
    success: bool
    message: str = ""
    require_input: bool = False
    prompt: str = ""
    actions: list[CommandAction] | None = None

    def __post_init__(self):
        if self.actions is None:
            self.actions = []


class BaseCommand(ABC):
    """Base class for all slash commands"""
    
    name: str
    description: str
    aliases: tuple[str, ...] = ()
    category: str = "General"
    usage: str = ""
    argument_hint: str = ""
    source: str = "builtin"
    run_policy: str = "immediate"

    @property
    def spec(self) -> CommandSpec:
        """Return the command's discoverable metadata."""
        return CommandSpec(
            name=self.name,
            description=self.description,
            aliases=tuple(self.aliases),
            category=self.category,
            usage=self.usage or f"/{self.name}",
            argument_hint=self.argument_hint,
            source=self.source,
            run_policy=self.run_policy,
        )

    def build_context(
        self,
        app: "CodeFlowApp",
        args: list[str],
        raw_input: str,
        input_name: str = "",
    ) -> CommandContext:
        return CommandContext(
            app=app,
            args=args,
            raw_input=raw_input,
            command_name=self.name,
            input_name=input_name or self.name,
        )
    
    @abstractmethod
    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the command"""
        pass
    
    def get_help(self) -> str:
        """Get help text for this command"""
        return f"/{self.name} - {self.description}"
