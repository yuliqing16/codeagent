"""Main TUI application"""

import asyncio
from textual.app import App
from textual.widgets import Header, Footer, Static
from textual.containers import Container
from textual.binding import Binding

from codeflow.config import load_settings
from codeflow.model.client import OpenAIClient
from codeflow.agent.core import Agent
from codeflow.agent.context import ContextManager
from codeflow.agent.history import SessionManager
from codeflow.tools.registry import ToolRegistry
from codeflow.tools.file_ops import FileReadTool, FileWriteTool, FileListTool
from codeflow.tools.shell import ShellExecTool
from codeflow.tui.widgets.chat import ChatWidget
from codeflow.tui.widgets.input import UserInput
from codeflow.tui.widgets.preview import PreviewWidget
from codeflow.tui.screens.model_select import ModelSelectScreen
from codeflow.skills.loader import SkillLoader


class CodeFlowApp(App):
    """CodeFlow TUI Application"""
    
    CSS = """
    Screen {
        layout: vertical;
    }
    
    #main-container {
        layout: grid;
        grid-size: 2 2;
        grid-columns: 2fr 1fr;
        grid-rows: 1fr 1fr;
    }
    
    .panel {
        border: solid green;
        padding: 1;
    }
    
    #chat-panel {
        column-span: 1;
        row-span: 2;
        overflow-y: auto;
    }
    
    #progress-panel, #preview-panel, #control-panel {
        column-span: 1;
        row-span: 1;
    }
    """
    
    BINDINGS = [
        Binding("m", "select_model", "Model"),
        Binding("s", "manage_skills", "Skills"),
        Binding("c", "clear_context", "Clear"),
        Binding("q", "quit", "Quit"),
    ]
    
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.session_manager = SessionManager()
        self._init_model_client()
        self._init_tools()
        self._init_agent()
        self._stream_buffer = ""
    
    def _init_model_client(self):
        """Initialize model client"""
        self.model_client = OpenAIClient(
            base_url=self.settings.model.base_url,
            api_key=self.settings.model.api_key
        )
        self.model_client.current_model = self.settings.model.current_model
    
    def _init_tools(self):
        """Initialize tool registry"""
        self.tools = ToolRegistry()
        self.tools.register(FileReadTool())
        self.tools.register(FileWriteTool())
        self.tools.register(FileListTool())
        self.tools.register(ShellExecTool(
            timeout=self.settings.tools.shell.timeout,
            blocked_commands=self.settings.tools.shell.blocked_commands
        ))
    
    def _init_agent(self):
        """Initialize agent"""
        self.agent = Agent(
            model_client=self.model_client,
            tools=self.tools,
            skills=SkillLoader(),
            on_stream=self._on_stream,
            on_tool_call=self._on_tool_call,
            on_subagent=self._on_subagent,
        )
    
    def _on_subagent(self, task_id: str, status: str):
        """Handle subagent progress"""
        self.notify(f"SubAgent [{task_id}]: {status}")
    
    def compose(self):
        yield Header()
        with Container(id="main-container"):
            yield ChatWidget(id="chat-panel", classes="panel")
            yield Container(
                Static("Progress Panel", id="progress-content"),
                id="progress-panel", classes="panel"
            )
            yield PreviewWidget(id="preview-panel", classes="panel")
            yield Container(
                Static("Control Panel", id="control-content"),
                id="control-panel", classes="panel"
            )
        yield UserInput(placeholder="Type a message...")
        yield Footer()
    
    def _on_stream(self, content: str):
        """Handle streaming content from agent"""
        self._stream_buffer += content
    
    def _on_tool_call(self, name: str, args: dict):
        """Handle tool call notification"""
        self.notify(f"Tool: {name}")
    
    def action_select_model(self):
        """Open model selection dialog"""
        self.push_screen(ModelSelectScreen(self.model_client))
    
    def action_manage_skills(self):
        """Show available skills"""
        skills = self.agent.list_skills()
        if skills:
            skill_list = "\n".join(f"- {name}" for name in skills)
            self.notify(f"Available skills:\n{skill_list}")
        else:
            self.notify("No skills loaded")
    
    def action_clear_context(self):
        """Clear conversation context and start new session"""
        chat = self.query_one("#chat-panel", ChatWidget)
        chat.clear()
        self.agent.context.clear()
        
        # Save current session and start new one
        if self.session_manager.get_current_session():
            self.session_manager.save_session()
        self.session_manager.create_session(model=self.model_client.current_model)
        
        self.notify("Context cleared, new session started")
    
    def show_file_preview(self, path: str, content: str):
        """Display a file in the preview panel"""
        preview = self.query_one("#preview-panel", PreviewWidget)
        preview.show_file(path, content)
    
    async def on_user_input_submitted(self, event: UserInput.Submitted):
        """Handle user input submission"""
        chat = self.query_one("#chat-panel", ChatWidget)
        user_text = event.text.strip()
        
        if not user_text:
            return
        
        # Ensure session exists
        if not self.session_manager.get_current_session():
            self.session_manager.create_session(model=self.model_client.current_model)
        
        chat.add_message("user", user_text)
        self.session_manager.add_message("user", user_text)
        
        if not self.model_client.api_key:
            chat.add_message("system", "Error: No API key configured. Set OPENAI_API_KEY environment variable.")
            return
        
        if not self.model_client.current_model:
            chat.add_message("system", "Error: No model selected. Press 'M' to select a model.")
            return
        
        # Process with agent
        self._stream_buffer = ""
        
        try:
            async for chunk in self.agent.process(user_text):
                # Streaming updates handled by callback
                pass
            
            # Display final response
            if self._stream_buffer:
                chat.add_message("assistant", self._stream_buffer)
                self.session_manager.add_message("assistant", self._stream_buffer)
                self.session_manager.save_session()  # Auto-save
            else:
                # Check for tool calls in context
                last_msg = self.agent.context.messages[-1] if self.agent.context.messages else None
                if last_msg and last_msg.role == "tool":
                    chat.add_message("assistant", f"Tool executed. See context for details.")
        
        except Exception as e:
            chat.add_message("system", f"Error: {str(e)}")
