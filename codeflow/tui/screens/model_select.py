"""Model selection screen"""

from textual.screen import Screen
from textual.widgets import Static, Button, ListView, ListItem, Label
from textual.containers import Container


class ModelSelectScreen(Screen):
    """Screen for selecting model"""
    
    CSS = """
    ModelSelectScreen {
        align: center middle;
    }
    
    #dialog {
        width: 60;
        height: 20;
        border: thick green;
        padding: 1;
        background: $surface;
    }
    
    Static.title {
        text-align: center;
        text-style: bold;
        margin-bottom: 1;
    }
    
    Button {
        margin-top: 1;
    }
    """
    
    def __init__(self, model_client, on_selected=None, **kwargs):
        super().__init__(**kwargs)
        self.model_client = model_client
        self.on_selected = on_selected
        self._models = []
    
    def compose(self):
        with Container(id="dialog"):
            yield Static("Select Model", classes="title")
            yield ListView(id="model-list")
            yield Button("Cancel", variant="error", id="cancel")
    
    async def on_mount(self):
        """Load models on mount"""
        try:
            if not self.model_client.api_key:
                self.notify("No API key configured", severity="error")
                return
            
            models = await self.model_client.list_models()
            self._models = models
            
            list_view = self.query_one("#model-list", ListView)
            for model in models:
                list_view.mount(ListItem(Label(model.id)))
            
            if not models:
                self.notify("No models available", severity="warning")
        except Exception as e:
            self.notify(f"Error loading models: {e}", severity="error")
    
    def on_list_view_selected(self, event: ListView.Selected):
        """Handle model selection"""
        idx = event.list_view.index
        if idx is not None and idx < len(self._models):
            selected = self._models[idx]
            if self.on_selected is not None:
                self.on_selected(selected.id)
            else:
                self.model_client.current_model = selected.id
            self.notify(f"Selected: {selected.id}")
            self.dismiss(True)
    
    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "cancel":
            self.dismiss(False)
