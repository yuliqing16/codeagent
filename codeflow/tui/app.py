"""Main TUI application"""

from textual.app import App
from textual.widgets import Header, Footer, Static
from textual.containers import Container
from textual.binding import Binding


class CodeFlowApp(App):
    """CodeFlow TUI Application"""
    
    CSS = """
    Screen {
        layout: vertical;
    }
    
    #main-container {
        layout: grid;
        grid-size: 2 2;
        grid-columns: 1fr 1fr;
        grid-rows: 1fr 1fr;
    }
    
    .panel {
        border: solid green;
        padding: 1;
    }
    
    #chat-panel {
        column-span: 1;
        row-span: 2;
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
            yield Static("Chat Panel", id="chat-panel", classes="panel")
            yield Static("Progress Panel", id="progress-panel", classes="panel")
            yield Static("Preview Panel", id="preview-panel", classes="panel")
            yield Static("Control Panel", id="control-panel", classes="panel")
        yield Footer()
    
    def action_select_model(self):
        self.notify("Model selection not implemented yet")
    
    def action_manage_skills(self):
        self.notify("Skills management not implemented yet")
    
    def action_clear_context(self):
        if self.agent:
            self.agent.context.clear()
            self.notify("Context cleared")
        else:
            self.notify("No agent initialized")
