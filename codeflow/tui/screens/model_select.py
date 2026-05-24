"""Model and endpoint management screens"""

import json

from codeflow.config.settings import ModelEndpointSettings
from textual.screen import ModalScreen
from textual.widgets import (
    Static,
    Button,
    ListView,
    ListItem,
    Label,
    Input,
    Select,
    Checkbox,
    TextArea,
)
from textual.containers import Container, Horizontal, Vertical
from textual.binding import Binding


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
            if not any(getattr(endpoint, "api_key", "") for endpoint in self.model_client.enabled_endpoints()):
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


class EndpointManagerScreen(ModalScreen):
    """Modal screen for managing model API endpoints."""

    CSS = """
    EndpointManagerScreen {
        align: center middle;
    }

    #endpoint-dialog {
        width: 80;
        height: 26;
        border: thick $accent;
        padding: 1 2;
        background: $surface;
    }

    #endpoint-body {
        height: 1fr;
    }

    #endpoint-list-pane {
        width: 14;
    }

    #endpoint-list {
        height: 1fr;
        margin-bottom: 1;
    }

    #endpoint-list ListItem {
        padding: 0 1;
        height: 1;
    }

    #endpoint-list ListItem:hover {
        background: $primary 20%;
    }

    #endpoint-list ListItem.-active {
        background: $primary 30%;
    }

    .list-buttons {
        height: 3;
    }

    .list-buttons Button {
        margin-right: 1;
    }

    #endpoint-form {
        width: 1fr;
        padding-left: 1;
    }

    .form-row {
        height: 1;
        margin-bottom: 0;
    }

    .form-label {
        width: 8;
        color: $text-muted;
    }

    .form-input {
        width: 1fr;
    }

    #endpoint-enabled-row {
        margin-top: 0;
        margin-bottom: 0;
    }

    #endpoint-params-popup {
        display: none;
        width: 1fr;
        height: 5;
        margin-top: 0;
    }

    TextArea#endpoint-request-params {
        height: 5;
        border: round $panel;
    }

    .bottom-buttons {
        height: 3;
        margin-top: 1;
    }

    .bottom-buttons Button {
        margin-right: 1;
    }

    Static.title {
        text-align: center;
        text-style: bold;
        margin-bottom: 1;
    }
    """

    BINDINGS = [
        Binding("escape", "dismiss_screen", "Close"),
    ]

    def __init__(self, settings, on_saved=None, **kwargs):
        super().__init__(**kwargs)
        self.settings = settings
        self.on_saved = on_saved
        self._selected_id = ""
        self._dirty = False

    def compose(self):
        with Container(id="endpoint-dialog"):
            yield Static("Model Endpoints", classes="title")
            with Horizontal(id="endpoint-body"):
                with Vertical(id="endpoint-list-pane"):
                    yield ListView(id="endpoint-list")
                    with Horizontal(classes="list-buttons"):
                        yield Button("+New", id="new-endpoint")
                        yield Button("Delete", variant="error", id="delete-endpoint")
                with Vertical(id="endpoint-form"):
                    with Horizontal(classes="form-row"):
                        yield Static("ID", classes="form-label")
                        yield Input(id="endpoint-id", classes="form-input", compact=True)
                    with Horizontal(classes="form-row"):
                        yield Static("Name", classes="form-label")
                        yield Input(id="endpoint-name", classes="form-input", compact=True)
                    with Horizontal(classes="form-row"):
                        yield Static("URL", classes="form-label")
                        yield Input(id="endpoint-base-url", classes="form-input", compact=True)
                    with Horizontal(classes="form-row"):
                        yield Static("Key", classes="form-label")
                        yield Input(id="endpoint-api-key", classes="form-input", compact=True)
                    with Horizontal(classes="form-row"):
                        yield Static("Proto", classes="form-label")
                        yield Select(
                            [("Chat Completions", "chat"), ("Responses", "responses")],
                            id="endpoint-protocol",
                            allow_blank=False,
                            classes="form-input",
                            compact=True,
                        )
                    with Horizontal(classes="form-row"):
                        yield Static("Model", classes="form-label")
                        yield Input(id="endpoint-default-model", classes="form-input", compact=True)
                    with Horizontal(classes="form-row", id="endpoint-enabled-row"):
                        yield Checkbox("Enabled", id="endpoint-enabled", compact=True)
                    with Horizontal(classes="form-row"):
                        yield Static("Params", classes="form-label")
                        yield Input(id="endpoint-params-inline", placeholder="{}", classes="form-input", compact=True)
                    with Vertical(id="endpoint-params-popup"):
                        yield TextArea("{}", id="endpoint-request-params", language="json")
            with Horizontal(classes="bottom-buttons"):
                yield Button("Save", variant="success", id="save-endpoint")
                yield Button("Activate", variant="primary", id="set-current-endpoint")
                yield Button("Close", id="close-endpoints")

    def on_mount(self):
        ensure_endpoint_list = getattr(self.settings.model, "ensure_endpoint_list", None)
        if callable(ensure_endpoint_list):
            ensure_endpoint_list()
        if not self.settings.model.endpoints:
            self.settings.model.upsert_endpoint(
                ModelEndpointSettings(
                    id=self.settings.model.current_endpoint or "default",
                    base_url=self.settings.model.base_url,
                    api_key=self.settings.model.api_key,
                    default_model=self.settings.model.current_model,
                    request_params=dict(self.settings.model.request_params or {}),
                )
            )
        active = self.settings.model.active_endpoint()
        self._selected_id = active.id if active else self.settings.model.endpoints[0].id
        self._populate_endpoint_list()
        self._load_endpoint(self._selected_id)
        self._dirty = False
        self.call_after_refresh(self._focus_initial_field)

    def _focus_initial_field(self):
        """Focus the first editable field when the endpoint manager opens."""
        try:
            self.query_one("#endpoint-id", Input).focus()
        except Exception:
            pass

    def _populate_endpoint_list(self):
        list_view = self.query_one("#endpoint-list", ListView)
        list_view.clear()
        active_id = self.settings.model.current_endpoint
        for endpoint in self.settings.model.endpoints:
            marker = ">" if endpoint.id == active_id else " "
            list_view.mount(ListItem(Label(f"{marker} {endpoint.name or endpoint.id}")))

    def _load_endpoint(self, endpoint_id: str):
        endpoint = self.settings.model.endpoint_by_id(endpoint_id)
        if endpoint is None:
            return
        self._selected_id = endpoint.id
        self.query_one("#endpoint-id", Input).value = endpoint.id
        self.query_one("#endpoint-name", Input).value = endpoint.name
        self.query_one("#endpoint-base-url", Input).value = endpoint.base_url
        self.query_one("#endpoint-api-key", Input).value = endpoint.api_key
        self.query_one("#endpoint-protocol", Select).value = endpoint.protocol
        self.query_one("#endpoint-default-model", Input).value = endpoint.default_model
        self.query_one("#endpoint-enabled", Checkbox).value = endpoint.enabled
        params_text = json.dumps(endpoint.request_params or {}, sort_keys=True)
        self.query_one("#endpoint-params-inline", Input).value = params_text
        self.query_one("#endpoint-request-params", TextArea).load_text(
            json.dumps(endpoint.request_params or {}, indent=2, sort_keys=True)
        )
        self._dirty = False

    def _get_params_json(self) -> dict | None:
        popup = self.query_one("#endpoint-params-popup", Vertical)
        inline_val = self.query_one("#endpoint-params-inline", Input).value.strip()
        if popup.display:
            raw = self.query_one("#endpoint-request-params", TextArea).text.strip() or "{}"
        elif inline_val:
            raw = inline_val
        else:
            raw = "{}"
        try:
            result = json.loads(raw)
        except json.JSONDecodeError as exc:
            self.notify(f"Params JSON error: {exc}", severity="error")
            return None
        if not isinstance(result, dict):
            self.notify("Params must be a JSON object", severity="error")
            return None
        return result

    def _form_endpoint(self) -> ModelEndpointSettings | None:
        endpoint_id = self.query_one("#endpoint-id", Input).value.strip()
        base_url = self.query_one("#endpoint-base-url", Input).value.strip()
        if not endpoint_id:
            self.notify("Endpoint ID is required", severity="error")
            return None
        if not base_url:
            self.notify("Base URL is required", severity="error")
            return None

        request_params = self._get_params_json()
        if request_params is None:
            return None

        protocol_value = self.query_one("#endpoint-protocol", Select).value
        protocol = str(protocol_value or "chat")
        if protocol not in {"chat", "responses"}:
            protocol = "chat"

        return ModelEndpointSettings(
            id=endpoint_id,
            name=self.query_one("#endpoint-name", Input).value,
            base_url=base_url,
            api_key=self.query_one("#endpoint-api-key", Input).value,
            protocol=protocol,
            default_model=self.query_one("#endpoint-default-model", Input).value.strip(),
            enabled=self.query_one("#endpoint-enabled", Checkbox).value,
            request_params=request_params,
        )

    def _save_form(self) -> ModelEndpointSettings | None:
        endpoint = self._form_endpoint()
        if endpoint is None:
            return None
        old_id = self._selected_id
        old_current_model = self.settings.model.current_model
        old_ref_endpoint, old_raw_model = self.settings.model.split_model_reference(
            old_current_model
        )
        if endpoint.id != old_id and self.settings.model.endpoint_by_id(endpoint.id):
            self.notify(f"Endpoint ID already exists: {endpoint.id}", severity="error")
            return None
        for index, existing in enumerate(self.settings.model.endpoints):
            if existing.id == old_id:
                self.settings.model.endpoints[index] = endpoint
                break
        else:
            self.settings.model.endpoints.append(endpoint)
        if self.settings.model.current_endpoint == old_id:
            self.settings.model.current_endpoint = endpoint.id
            if old_ref_endpoint == old_id and old_raw_model:
                self.settings.model.current_model = self.settings.model.model_reference(
                    endpoint.id,
                    old_raw_model,
                )
            elif endpoint.default_model:
                self.settings.model.current_model = self.settings.model.model_reference(
                    endpoint.id,
                    endpoint.default_model,
                )
        self._selected_id = endpoint.id
        self.settings.model.sync_active_endpoint()
        if self.on_saved is not None:
            self.on_saved()
        self._populate_endpoint_list()
        self._load_endpoint(endpoint.id)
        return endpoint

    def _new_endpoint_id(self) -> str:
        index = len(self.settings.model.endpoints) + 1
        while self.settings.model.endpoint_by_id(f"endpoint-{index}") is not None:
            index += 1
        return f"endpoint-{index}"

    def on_list_view_selected(self, event: ListView.Selected):
        if event.list_view.id != "endpoint-list":
            return
        index = event.list_view.index
        if index is None or index >= len(self.settings.model.endpoints):
            return
        self._load_endpoint(self.settings.model.endpoints[index].id)

    def on_input_changed(self, event: Input.Changed):
        if event.input.id and event.input.id.startswith("endpoint-") and event.input.id != "endpoint-params-inline":
            self._dirty = True

    def on_checkbox_changed(self, event: Checkbox.Changed):
        if event.checkbox.id == "endpoint-enabled":
            self._dirty = True

    def on_button_pressed(self, event: Button.Pressed):
        button_id = event.button.id
        if button_id == "close-endpoints":
            if self._dirty:
                self.notify("Unsaved changes. Save first or press Close again to discard.", severity="warning")
                self._dirty = False
                return
            self.dismiss(False)
            return
        if button_id == "new-endpoint":
            endpoint = ModelEndpointSettings(
                id=self._new_endpoint_id(),
                name="New Endpoint",
                base_url="https://api.openai.com/v1",
            )
            self.settings.model.endpoints.append(endpoint)
            self._selected_id = endpoint.id
            self._populate_endpoint_list()
            self._load_endpoint(endpoint.id)
            return
        if button_id == "delete-endpoint":
            if len(self.settings.model.endpoints) <= 1:
                self.notify("At least one endpoint is required", severity="warning")
                return
            self.settings.model.endpoints = [
                endpoint
                for endpoint in self.settings.model.endpoints
                if endpoint.id != self._selected_id
            ]
            if self.settings.model.current_endpoint == self._selected_id:
                self.settings.model.current_endpoint = self.settings.model.endpoints[0].id
                next_endpoint = self.settings.model.active_endpoint()
                if next_endpoint is not None and next_endpoint.default_model:
                    self.settings.model.current_model = self.settings.model.model_reference(
                        next_endpoint.id,
                        next_endpoint.default_model,
                    )
                else:
                    self.settings.model.current_model = ""
            self.settings.model.sync_active_endpoint()
            if self.on_saved is not None:
                self.on_saved()
            self._selected_id = self.settings.model.current_endpoint
            self._populate_endpoint_list()
            self._load_endpoint(self._selected_id)
            self._dirty = False
            return
        if button_id == "save-endpoint":
            endpoint = self._save_form()
            if endpoint is not None:
                self.notify(f"Saved endpoint: {endpoint.id}")
            return
        if button_id == "set-current-endpoint":
            endpoint = self._save_form()
            if endpoint is None:
                return
            self.settings.model.current_endpoint = endpoint.id
            if endpoint.default_model:
                self.settings.model.set_current_model(
                    self.settings.model.model_reference(endpoint.id, endpoint.default_model)
                )
            else:
                self.settings.model.sync_active_endpoint()
            if self.on_saved is not None:
                self.on_saved()
            self._populate_endpoint_list()
            self.notify(f"Current endpoint: {endpoint.id}")

    def on_input_submitted(self, event: Input.Submitted):
        if event.input.id == "endpoint-params-inline":
            inline_val = event.input.value.strip()
            try:
                parsed = json.loads(inline_val) if inline_val else {}
                formatted = json.dumps(parsed, indent=2, sort_keys=True)
            except json.JSONDecodeError:
                formatted = inline_val
            self.query_one("#endpoint-request-params", TextArea).load_text(formatted)
            popup = self.query_one("#endpoint-params-popup", Vertical)
            popup.display = True
            self.query_one("#endpoint-request-params", TextArea).focus()

    def action_dismiss_screen(self):
        if self._dirty:
            self.notify("Unsaved changes. Save first or press Esc again to discard.", severity="warning")
            self._dirty = False
            return
        self.dismiss(False)
