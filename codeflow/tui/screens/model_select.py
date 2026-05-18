"""Model selection screen"""

from textual.screen import ModalScreen
from textual.widgets import Static, Button, ListView, ListItem, Label, Input
from textual.containers import Container, Vertical


class ModelSelectScreen(ModalScreen):
    """Modal screen for selecting model with search/filter support"""

    CSS = """
    ModelSelectScreen {
        align: center middle;
    }

    #dialog {
        width: 64;
        height: 24;
        border: thick green;
        padding: 1 2;
        background: $surface;
    }

    Static.title {
        text-align: center;
        text-style: bold;
        margin-bottom: 1;
    }

    #model-search {
        margin-bottom: 1;
    }

    #model-list {
        height: 1fr;
    }

    #model-loading {
        text-align: center;
        color: $text-muted;
        margin-bottom: 1;
    }

    #model-empty {
        text-align: center;
        color: $warning;
        display: none;
        margin-bottom: 1;
    }

    Button {
        margin-top: 1;
    }

    ListItem {
        padding: 0 1;
    }

    ListItem:hover {
        background: $primary 20%;
    }

    ListItem.-active {
        background: $primary 30%;
        color: $text;
    }
    """

    def __init__(self, model_client, on_selected=None, **kwargs):
        super().__init__(**kwargs)
        self.model_client = model_client
        self.on_selected = on_selected
        self._models = []
        self._filtered_models = []

    def compose(self):
        with Container(id="dialog"):
            yield Static("Select Model", classes="title")
            yield Input(placeholder="Search models...", id="model-search")
            yield Static("Loading models...", id="model-loading")
            yield Static("No models found", id="model-empty")
            yield ListView(id="model-list")
            yield Button("Cancel", variant="error", id="cancel")

    async def on_mount(self):
        """Load models on mount"""
        try:
            if not self.model_client.api_key:
                self.notify("No API key configured", severity="error")
                self._hide_loading()
                self._show_empty()
                return

            models = await self.model_client.list_models()
            self._models = models
            self._filtered_models = list(models)
            self._hide_loading()

            if not models:
                self._show_empty()
                return

            self._populate_list(self._filtered_models)
            self._focus_list()

        except Exception as e:
            self._hide_loading()
            self._show_empty()
            self.notify(f"Error loading models: {e}", severity="error")

    def _hide_loading(self):
        try:
            loading = self.query_one("#model-loading", Static)
            loading.display = False
        except Exception:
            pass

    def _show_empty(self):
        try:
            empty = self.query_one("#model-empty", Static)
            empty.display = True
        except Exception:
            pass

    def _populate_list(self, models):
        """Populate the list view with given models"""
        list_view = self.query_one("#model-list", ListView)
        list_view.clear()
        for model in models:
            list_view.mount(ListItem(Label(model.id)))

    def _focus_list(self):
        """Focus the list view for keyboard navigation"""
        try:
            list_view = self.query_one("#model-list", ListView)
            list_view.focus()
        except Exception:
            pass

    def on_input_changed(self, event: Input.Changed):
        """Filter models when search text changes"""
        if event.input.id != "model-search":
            return
        query = event.value.strip().lower()
        if not query:
            self._filtered_models = list(self._models)
        else:
            self._filtered_models = [
                m for m in self._models if query in m.id.lower()
            ]
        self._populate_list(self._filtered_models)
        empty = self.query_one("#model-empty", Static)
        empty.display = len(self._filtered_models) == 0

    def on_list_view_selected(self, event: ListView.Selected):
        """Handle model selection"""
        idx = event.list_view.index
        if idx is not None and idx < len(self._filtered_models):
            selected = self._filtered_models[idx]
            if self.on_selected is not None:
                self.on_selected(selected.id)
            else:
                self.model_client.current_model = selected.id
                self.notify(f"Selected: {selected.id}")
            self.dismiss(True)

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "cancel":
            self.dismiss(False)

    def on_key(self, event):
        """Handle Escape to close and allow keyboard navigation in list"""
        if event.key == "escape":
            self.dismiss(False)
            event.prevent_default()
