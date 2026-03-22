"""Main TUI application"""

from textual.app import App
from textual.widgets import Header, Footer
from textual.containers import Container
from textual.binding import Binding

from codeflow.tui.widgets.chat import ChatWidget
from codeflow.tui.widgets.input import UserInput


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
        self.model_client = None
        self.agent = None
    
    def compose(self):
        yield Header()
        with Container(id="main-container"):
            yield ChatWidget(id="chat-panel", classes="panel")
            yield Container(id="progress-panel", classes="panel")
            yield Container(id="preview-panel", classes="panel")
            yield Container(id="control-panel", classes="panel")
        yield UserInput(placeholder="Type a message...")
        yield Footer()
    
    def action_select_model(self):
        self.notify("Model selection not implemented yet")
    
    def action_manage_skills(self):
        self.notify("Skills management not implemented yet")
    
    def action_clear_context(self):
        chat = self.query_one("#chat-panel", ChatWidget)
        chat.clear()
        if self.agent:
            self.agent.context.clear()
        self.notify("Context cleared")
    
    async def on_user_input_submitted(self, event: UserInput.Submitted):
        """Handle user input"""
        chat = self.query_one("#chat-panel", ChatWidget)
        chat.add_message("user", event.text)
        
        if not self.model_client or not self.model_client.current_model:
            self.notify("Please select a model first (M)", severity="warning")
            return
        
        # Placeholder - actual agent processing in Task 11
        chat.add_message("assistant", "Agent response will be here after integration...")