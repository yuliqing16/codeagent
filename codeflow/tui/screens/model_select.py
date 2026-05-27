"""Model and endpoint management screens"""

import asyncio
import json

from codeflow.config.settings import ModelEndpointSettings
from codeflow.model.client import ModelInfo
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
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.binding import Binding


class ModelSelectScreen(ModalScreen):
    """Modal screen for selecting model from the user-chosen models pool."""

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
        self._filtered_models: list[ModelInfo] = []

    def compose(self):
        with Container(id="dialog"):
            yield Static("Select Model", classes="title")
            yield Input(placeholder="Search models...", id="model-search")
            yield Static("No models selected yet. Use /auth to pick models first.", id="model-empty")
            yield ListView(id="model-list")
            yield Button("Cancel", variant="error", id="cancel")

    def on_mount(self):
        """Populate from pre-selected models in endpoints."""
        self._populate_from_selected()

    # ------------------------------------------------------------------
    # Model pool helpers
    # ------------------------------------------------------------------

    def _all_selected_models(self) -> list[ModelInfo]:
        """Collect all selected models across every enabled endpoint."""
        models: list[ModelInfo] = []
        endpoints = self.model_client.enabled_endpoints()
        if not endpoints and self.model_client.active_endpoint() is not None:
            endpoints = [self.model_client.active_endpoint()]

        multi = len(endpoints) > 1 or any(ep.id != "default" for ep in endpoints)

        for endpoint in endpoints:
            for raw_id in endpoint.selected_models:
                display_id = f"{endpoint.id}/{raw_id}" if multi else raw_id
                models.append(
                    ModelInfo(
                        id=display_id,
                        owned_by="",
                        endpoint_id=endpoint.id,
                        endpoint_name=endpoint.name,
                        raw_id=raw_id,
                        protocol=endpoint.protocol,
                    )
                )
        return models

    def _populate_from_selected(self):
        models = self._all_selected_models()
        self._filtered_models = list(models)
        self._populate_list(self._filtered_models)
        empty = self.query_one("#model-empty", Static)
        empty.display = len(models) == 0
        if models:
            self._focus_list()

    # ------------------------------------------------------------------
    # UI helpers
    # ------------------------------------------------------------------

    def _populate_list(self, models):
        """Populate the list view with given models."""
        list_view = self.query_one("#model-list", ListView)
        list_view.clear()
        for model in models:
            list_view.mount(ListItem(Label(model.id)))

    def _focus_list(self):
        """Focus the list view for keyboard navigation."""
        try:
            list_view = self.query_one("#model-list", ListView)
            list_view.focus()
        except Exception:
            pass

    def on_input_changed(self, event: Input.Changed):
        """Filter models when search text changes."""
        if event.input.id != "model-search":
            return
        query = event.value.strip().lower()
        if not query:
            self._filtered_models = list(self._all_selected_models())
        else:
            self._filtered_models = [
                m for m in self._all_selected_models() if query in m.id.lower()
            ]
        self._populate_list(self._filtered_models)
        empty = self.query_one("#model-empty", Static)
        empty.display = len(self._filtered_models) == 0

    def on_list_view_selected(self, event: ListView.Selected):
        """Handle model selection."""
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
        """Handle Escape to close and allow keyboard navigation in list."""
        if event.key == "escape":
            self.dismiss(False)
            event.prevent_default()


# ======================================================================
# Endpoint Manager
# ======================================================================


class EndpointManagerScreen(ModalScreen):
    """Modal screen for managing model API endpoints with model discovery."""

    CSS = """
    EndpointManagerScreen {
        align: center middle;
    }

    #endpoint-dialog {
        width: 82;
        height: 34;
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

    #models-section {
        height: 1fr;
        margin-top: 1;
        border: round $panel;
        padding: 0 1;
    }

    #models-header {
        height: 1;
    }

    #models-header Static {
        width: 1fr;
    }

    #models-discover-btn, #models-refresh-btn {
        margin-left: 1;
    }

    #models-loading {
        text-align: center;
        color: $text-muted;
        display: none;
    }

    #models-checkboxes {
        height: 1fr;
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

    def __init__(self, settings, model_client=None, on_saved=None, **kwargs):
        super().__init__(**kwargs)
        self.settings = settings
        self.model_client = model_client
        self.on_saved = on_saved
        self._selected_id = ""
        self._dirty = False
        # Cache of discovered models per endpoint: {endpoint_id: [raw_model_id, ...]}
        self._discovered_models: dict[str, list[str]] = {}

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
                    with Horizontal(classes="form-row", id="endpoint-enabled-row"):
                        yield Checkbox("Enabled", id="endpoint-enabled", compact=True)
                    with Horizontal(classes="form-row"):
                        yield Static("DefModel", classes="form-label")
                        yield Input(id="endpoint-default-model", placeholder="auto", classes="form-input", compact=True)
                    with Horizontal(classes="form-row"):
                        yield Static("Params", classes="form-label")
                        yield Input(id="endpoint-params-inline", placeholder="{}", classes="form-input", compact=True)
                    with Vertical(id="endpoint-params-popup"):
                        yield TextArea("{}", id="endpoint-request-params", language="json")
                    # ----- Model discovery & selection section -----
                    with Vertical(id="models-section"):
                        with Horizontal(id="models-header"):
                            yield Static("Models", classes="form-label")
                            yield Button("Discover", variant="primary", id="models-discover-btn")
                            yield Button("Refresh", variant="default", id="models-refresh-btn")
                        yield Static("Loading models...", id="models-loading")
                        with VerticalScroll(id="models-checkboxes"):
                            pass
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

    # ------------------------------------------------------------------
    # Endpoint list pane
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Load / save form
    # ------------------------------------------------------------------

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
        # Populate model checkboxes from the endpoint's selected_models
        self._populate_model_checkboxes(endpoint)
        self._dirty = False

    def _populate_model_checkboxes(self, endpoint: ModelEndpointSettings):
        """Render checkbox list for the endpoint's selected (and discovered) models."""
        container = self.query_one("#models-checkboxes", VerticalScroll)
        container.remove_children()

        selected_set = set(endpoint.selected_models)
        discovered = self._discovered_models.get(endpoint.id, [])

        if not discovered and not selected_set:
            container.mount(Static("  No models discovered yet. Click Discover."))
            return

        # Merge: discovered first (preserving order), then any selected that aren't in discovered
        all_model_ids: list[str] = []
        seen: set[str] = set()
        for mid in discovered:
            if mid not in seen:
                all_model_ids.append(mid)
                seen.add(mid)
        for mid in sorted(selected_set - seen):
            all_model_ids.append(mid)

        for mid in all_model_ids:
            checked = mid in selected_set
            # Do NOT use model-id as part of the widget id – model names can
            # contain characters (e.g. '/') that Textual rejects.  The label
            # is sufficient for reading back the selection via .label.
            container.mount(Checkbox(mid, value=checked))

    def _collect_selected_models_from_checkboxes(self) -> list[str]:
        """Read the current state of model checkboxes and return selected model IDs."""
        selected: list[str] = []
        container = self.query_one("#models-checkboxes", VerticalScroll)
        for child in container.children:
            if isinstance(child, Checkbox) and child.value:
                # id format: model-cb-{model_id}
                mid = child.label
                selected.append(str(mid))
        return selected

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

        selected_models = self._collect_selected_models_from_checkboxes()
        # Derive default_model from the first selected model if not already set
        default_model = self.query_one("#endpoint-default-model", Input).value.strip()

        return ModelEndpointSettings(
            id=endpoint_id,
            name=self.query_one("#endpoint-name", Input).value,
            base_url=base_url,
            api_key=self.query_one("#endpoint-api-key", Input).value,
            protocol=protocol,
            default_model=default_model,
            enabled=self.query_one("#endpoint-enabled", Checkbox).value,
            request_params=request_params,
            selected_models=selected_models,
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

    # ------------------------------------------------------------------
    # Model discovery
    # ------------------------------------------------------------------

    async def _discover_models(self):
        """Fetch models from the current endpoint's URL and populate checkboxes."""
        base_url = self.query_one("#endpoint-base-url", Input).value.strip()
        api_key = self.query_one("#endpoint-api-key", Input).value.strip()
        endpoint_id = self.query_one("#endpoint-id", Input).value.strip()

        if not base_url or not api_key:
            self.notify("URL and API Key are required to discover models", severity="error")
            return

        loading = self.query_one("#models-loading", Static)
        loading.display = True

        try:
            model_ids = await self._fetch_model_list(base_url, api_key)
            self._discovered_models[endpoint_id] = model_ids

            # Build a temporary endpoint-like object for the checkbox population
            current_selected = self._collect_selected_models_from_checkboxes()
            temp_endpoint = ModelEndpointSettings(
                id=endpoint_id,
                selected_models=current_selected,
            )
            self._populate_model_checkboxes(temp_endpoint)
            self.notify(f"Found {len(model_ids)} model(s)")
        except Exception as exc:
            self.notify(f"Failed to discover models: {exc}", severity="error")
        finally:
            loading.display = False

    @staticmethod
    def _normalize_base_url(url: str) -> str:
        """Strip trailing slash and trailing /v1 so paths can be appended consistently."""
        url = url.rstrip("/")
        if url.endswith("/v1"):
            url = url[:-3]
        return url

    async def _fetch_model_list(self, base_url: str, api_key: str) -> list[str]:
        """Call the /v1/models endpoint and return raw model ID list."""
        base_url = self._normalize_base_url(base_url)
        url = f"{base_url}/v1/models"
        headers = {"Authorization": f"Bearer {api_key}"}

        if self.model_client is not None:
            client = self.model_client.client
            resp = await client.get(url, headers=headers)
        else:
            import httpx
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(url, headers=headers)

        resp.raise_for_status()
        data = resp.json()
        return [
            m["id"]
            for m in data.get("data", [])
            if isinstance(m, dict) and m.get("id")
        ]

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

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
        else:
            # Model checkboxes (no id) live inside #models-checkboxes
            for parent in event.checkbox.ancestors:
                if getattr(parent, "id", None) == "models-checkboxes":
                    self._dirty = True
                    break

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
            # If there are selected models, pick the first as default
            if endpoint.selected_models:
                first_model = endpoint.selected_models[0]
                self.settings.model.set_current_model(
                    self.settings.model.model_reference(endpoint.id, first_model)
                )
            elif endpoint.default_model:
                self.settings.model.set_current_model(
                    self.settings.model.model_reference(endpoint.id, endpoint.default_model)
                )
            else:
                self.settings.model.sync_active_endpoint()
            if self.on_saved is not None:
                self.on_saved()
            self._populate_endpoint_list()
            self.notify(f"Current endpoint: {endpoint.id}")
        if button_id in ("models-discover-btn", "models-refresh-btn"):
            self.run_worker(self._discover_models(), exclusive=True)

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
