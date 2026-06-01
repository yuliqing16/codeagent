"""Settings management screen - edit all non-model configuration."""

from pathlib import Path
from typing import Any, Optional, get_type_hints

from pydantic import BaseModel
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    Checkbox,
    Input,
    Label,
    ListItem,
    ListView,
    Select,
    Static,
    TextArea,
)
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.binding import Binding

from codeflow.config.paths import get_global_config_path
from codeflow.config.settings import (
    AgentSettings,
    RetrySettings,
    save_settings,
    ShellToolSettings,
    SubAgentSettings,
    ToolSettings,
    UISettings,
)

# ── Field descriptor ──────────────────────────────────────────────────


class SettingField:
    """Describes a single editable setting field and its path in the Settings tree."""

    def __init__(
        self,
        label: str,
        key: str,
        field_type: type,
        path: tuple[str, ...],
        default: Any = None,
        description: str = "",
    ):
        self.label = label
        self.key = key
        self.field_type = field_type
        self.path = path  # e.g. ("agent", "max_context_tokens")
        self.default = default
        self.description = description

    @property
    def widget_id(self) -> str:
        return "sf-" + "-".join(self.path)

    @property
    def section_name(self) -> str:
        return self.path[0] if self.path else ""


# ── Introspection helpers ──────────────────────────────────────────────

IGNORED_KEYS = {"model", "agents"}  # Model and agents handled separately via /endpoints

TYPE_LABEL_MAP = {
    "model_client": "Model (use /endpoints)",
}


def _get_description(model_class: type, field_name: str) -> str:
    """Extract comment/docstring from field definition."""
    field_info = model_class.model_fields.get(field_name)
    if field_info and field_info.description:
        return field_info.description
    return ""


def _collect_fields(
    model: BaseModel,
    path: tuple[str, ...] = (),
) -> list[SettingField]:
    """Recursively collect editable fields from a Pydantic model."""
    fields: list[SettingField] = []
    hints = get_type_hints(type(model))
    for key, value in model.model_dump().items():
        full_path = path + (key,)
        field_type = hints.get(key, type(value) if value is not None else str)
        description = _get_description(type(model), key)
        default = _get_default(type(model), key)

        # Skip model settings (handled separately)
        if full_path[0] in IGNORED_KEYS:
            continue

        # Nested model → recurse (use type hint to detect BaseModel subclasses,
        # because model_dump() serialises them to plain dicts)
        if isinstance(field_type, type) and issubclass(field_type, BaseModel):
            nested_model = getattr(model, key)
            fields.extend(_collect_fields(nested_model, full_path))
        elif isinstance(value, BaseModel):
            fields.extend(_collect_fields(value, full_path))
        else:
            fields.append(
                SettingField(
                    label=key.replace("_", " ").title(),
                    key=key,
                    field_type=field_type,
                    path=full_path,
                    default=default,
                    description=description,
                )
            )
    return fields


def _get_default(model_class: type[BaseModel], field_name: str) -> Any:
    """Get the default value for a field from its Pydantic model definition."""
    field_info = model_class.model_fields.get(field_name)
    if field_info is None:
        return None
    # DefaultFactory → call it to get the value
    if field_info.default_factory is not None:
        try:
            return field_info.default_factory()
        except Exception:
            return None
    return field_info.default


def _set_nested(obj: BaseModel, path: tuple[str, ...], value: Any) -> None:
    """Set a value on a nested pydantic model by path tuple."""
    current = obj
    for part in path[:-1]:
        current = getattr(current, part)
    setattr(current, path[-1], value)


def _get_nested(obj: BaseModel, path: tuple[str, ...]) -> Any:
    """Get a value from a nested pydantic model by path tuple."""
    current = obj
    for part in path:
        current = getattr(current, part)
    return current


# ── Widget builders ────────────────────────────────────────────────────

SECTION_LABELS: dict[str, str] = {
    "agent": "Agent",
    "tools": "Tools",
    "ui": "UI",
    "subagent": "SubAgent",
    "retry": "Retry",
    "shell": "Shell Tool",
    "agents": "Agent Roles",
}


def _section_title(name: str) -> str:
    return SECTION_LABELS.get(name, name.replace("_", " ").title())


async def _read_settings_config_path() -> Path:
    """Get the current config path or default."""
    from codeflow.config.paths import get_global_config_path

    for candidate in [
        get_global_config_path(),
        get_global_config_path().with_suffix(".yml"),
        get_global_config_path().with_suffix(".toml"),
        Path.home() / ".codflow" / "config.yaml",
        Path.home() / ".codflow" / "config.yml",
        Path.home() / ".codflow" / "config.toml",
    ]:
        if candidate.exists():
            return candidate
    return get_global_config_path()


# ── Screen ─────────────────────────────────────────────────────────────


class SettingScreen(ModalScreen):
    """Modal screen for editing all non-model settings with live preview of
    current values."""

    CSS = """
    SettingScreen {
        align: center middle;
    }

    #settings-dialog {
        width: 100;
        height: 38;
        border: thick $accent;
        padding: 0 2 1 2;
        background: $surface;
    }

    #settings-header {
        height: 1;
        text-align: center;
        text-style: bold;
        margin-bottom: 1;
    }

    #settings-body {
        height: 1fr;
    }

    #settings-nav {
        width: 16;
        min-width: 14;
        border-right: solid $panel;
        padding-right: 1;
    }

    #settings-nav ListView {
        height: 1fr;
    }

    #settings-nav ListItem {
        padding: 0 1;
        height: 1;
    }

    #settings-nav ListItem:hover {
        background: $primary 20%;
    }

    #settings-nav ListItem.-active {
        background: $primary 30%;
    }

    #settings-content {
        width: 1fr;
        padding-left: 1;
    }

    #settings-fields {
        height: 1fr;
    }

    .field-row {
        height: auto;
        margin-bottom: 1;
    }

    .field-label {
        width: 24;
        color: $text-muted;
        padding-top: 0;
    }

    .field-input {
        width: 1fr;
    }

    .field-checkbox {
        width: auto;
    }

    .field-description {
        color: $text-disabled;
        text-style: italic;
        margin-left: 24;
    }

    #settings-footer {
        height: 1;
        margin-top: 1;
    }

    #settings-footer Button {
        min-width: 4;
        padding: 0 2;
        height: 1;
        margin-right: 1;
    }

    .section-header {
        text-style: bold;
        color: $primary;
        margin-bottom: 1;
    }
    """

    BINDINGS = [
        Binding("escape", "close", "Close"),
    ]

    def __init__(self, settings, app=None, **kwargs):
        super().__init__(**kwargs)
        self._settings = settings
        self._app = app
        self._fields: list[SettingField] = []
        self._modified = False
        self._current_section = ""

    def compose(self):
        with Container(id="settings-dialog"):
            yield Static("Settings", id="settings-header")
            with Horizontal(id="settings-body"):
                with Vertical(id="settings-nav"):
                    yield Static("Sections", classes="section-header")
                    yield ListView(id="section-list")
                with VerticalScroll(id="settings-content"):
                    yield Static("Select a section from the left", id="settings-fields")
            with Horizontal(id="settings-footer"):
                yield Button("Save", variant="success", id="save-settings", compact=True)
                yield Button("Reset", variant="warning", id="reset-section", compact=True)
                yield Button("+ Agent", variant="primary", id="add-agent", compact=True)
                yield Button("- Agent", variant="error", id="remove-agent", compact=True)
                yield Button("Close", variant="default", id="close-settings", compact=True)

    def on_mount(self):
        self._collect_and_populate()

    # ── Collection ─────────────────────────────────────────────────

    def _collect_and_populate(self):
        """Build field list and populate the nav."""
        self._fields = []
        self._section_keys: list[str] = []
        # Collect all non-model, non-agents fields
        sections: dict[str, BaseModel] = {}
        for key in ("agent", "tools", "ui", "subagent", "retry"):
            obj = getattr(self._settings, key, None)
            if obj is not None:
                sections[key] = obj

        for section_name, section_model in sections.items():
            self._fields.extend(_collect_fields(section_model, (section_name,)))

        # Populate section nav
        section_list = self.query_one("#section-list", ListView)

        seen_sections: set[str] = set()
        for f in self._fields:
            sec = f.section_name
            if sec and sec not in seen_sections:
                seen_sections.add(sec)
                self._section_keys.append(sec)
                section_list.mount(ListItem(Label(_section_title(sec))))

        # Add agents section
        self._section_keys.append("agents")
        section_list.mount(ListItem(Label(_section_title("agents"))))

        if self._section_keys:
            section_list.index = 0
            self._load_section(self._section_keys[0])

    # ── Section loading ────────────────────────────────────────────

    def _load_section(self, section_name: str):
        """Display settings form for a given section."""
        self._current_section = section_name
        container = self.query_one("#settings-fields")
        container.remove_children()

        if section_name == "agents":
            self._load_agents_section(container)
            return

        section_fields = [f for f in self._fields if f.section_name == section_name]
        if not section_fields:
            container.mount(Static("No settings in this section."))
            return

        for field in section_fields:
            current_value = _get_nested(self._settings, field.path)
            field_type = field.field_type
            origin = getattr(field_type, "__origin__", None)

            if field_type is bool:
                cb = Checkbox(field.label, value=bool(current_value), id=field.widget_id)
                container.mount(cb)
                if field.description:
                    container.mount(
                        Static(field.description, classes="field-description")
                    )
            elif origin is list or field_type is list:
                list_val = current_value or []
                text_val = "\n".join(str(item) for item in list_val)
                row = Vertical(classes="field-row")
                container.mount(row)
                row.mount(Label(field.label, classes="field-label"))
                text_area = TextArea(
                    text_val,
                    id=field.widget_id,
                    classes="field-input",
                    language=None,
                )
                text_area.styles.height = min(3 + len(list_val), 8)
                row.mount(text_area)
                if field.description:
                    row.mount(
                        Static(field.description, classes="field-description")
                    )
            else:
                input_type = "text"
                if field_type is int:
                    input_type = "number"
                elif field_type is float:
                    input_type = "number"

                row = Horizontal(classes="field-row")
                container.mount(row)
                row.mount(Label(field.label, classes="field-label"))
                inp = Input(
                    value=str(current_value) if current_value is not None else "",
                    id=field.widget_id,
                    classes="field-input",
                    type=input_type,
                )
                inp.styles.width = "1fr"
                row.mount(inp)
                if field.description:
                    container.mount(
                        Static(field.description, classes="field-description")
                    )

        self._modified = False

    def _load_agents_section(self, container):
        """Display agent roles editor."""
        from codeflow.config.settings import AgentRoleEntry

        agents = getattr(self._settings, "agents", None) or []
        if not agents:
            container.mount(Static("No agent roles configured. Click 'Add Agent' to add one."))
            return

        for idx, agent in enumerate(agents):
            agent_id = f"agent-{idx}"
            # Agent header
            container.mount(Static(f"--- Agent #{idx + 1} ---", classes="section-header"))

            # Name
            row = Horizontal(classes="field-row")
            container.mount(row)
            row.mount(Label("Name", classes="field-label"))
            row.mount(Input(value=agent.name, id=f"{agent_id}-name", classes="field-input"))

            # Description
            row = Horizontal(classes="field-row")
            container.mount(row)
            row.mount(Label("Description", classes="field-label"))
            row.mount(Input(value=agent.description, id=f"{agent_id}-desc", classes="field-input"))

            # Tools (comma-separated)
            tools_str = ", ".join(agent.tools) if agent.tools else ""
            row = Horizontal(classes="field-row")
            container.mount(row)
            row.mount(Label("Tools", classes="field-label"))
            row.mount(Input(value=tools_str, id=f"{agent_id}-tools", classes="field-input"))

            # Max turns
            row = Horizontal(classes="field-row")
            container.mount(row)
            row.mount(Label("Max Turns", classes="field-label"))
            row.mount(Input(value=str(agent.max_turns), id=f"{agent_id}-max-turns", classes="field-input", type="number"))

            # Timeout
            row = Horizontal(classes="field-row")
            container.mount(row)
            row.mount(Label("Timeout", classes="field-label"))
            row.mount(Input(value=str(agent.timeout), id=f"{agent_id}-timeout", classes="field-input", type="number"))

            # Allow writes
            container.mount(Checkbox("Allow Writes", value=agent.allow_writes, id=f"{agent_id}-writes"))

            # Instructions (textarea)
            row = Vertical(classes="field-row")
            container.mount(row)
            row.mount(Label("Instructions", classes="field-label"))
            ta = TextArea(
                agent.instructions,
                id=f"{agent_id}-instructions",
                classes="field-input",
                language=None,
            )
            ta.styles.height = min(3 + len(agent.instructions.split("\n")) if agent.instructions else 3, 8)
            row.mount(ta)

        self._modified = False

    # ── Read values from widgets ───────────────────────────────────

    def _read_widget_value(self, field: SettingField) -> Any:
        """Read the current value of a widget."""
        widget = self.query_one(f"#{field.widget_id}")
        field_type = field.field_type
        origin = getattr(field_type, "__origin__", None)

        if isinstance(widget, Checkbox):
            return widget.value
        elif isinstance(widget, TextArea):
            raw = widget.text.strip()
            if not raw:
                return []
            return [line.strip() for line in raw.split("\n") if line.strip()]
        elif isinstance(widget, Input):
            raw = widget.value.strip()
            if field_type is int:
                try:
                    return int(raw) if raw else 0
                except ValueError:
                    return 0
            elif field_type is float:
                try:
                    return float(raw) if raw else 0.0
                except ValueError:
                    return 0.0
            return raw
        return None

    # ── Actions ────────────────────────────────────────────────────

    def _on_changed(self):
        self._modified = True

    def on_checkbox_changed(self, event: Checkbox.Changed):
        self._on_changed()

    def on_input_changed(self, event: Input.Changed):
        self._on_changed()

    def on_text_area_changed(self, event: TextArea.Changed):
        self._on_changed()

    def on_list_view_selected(self, event):
        """Navigate to the selected section."""
        idx = event.list_view.index
        if idx is None or idx >= len(self._section_keys):
            return
        section_key = self._section_keys[idx]
        self._load_section(section_key)

    def on_button_pressed(self, event: Button.Pressed):
        button_id = event.button.id
        if button_id == "close-settings":
            if self._modified:
                self.notify(
                    "Unsaved changes. Save first or press Close again to discard.",
                    severity="warning",
                )
                self._modified = False
                return
            self.dismiss(False)
        elif button_id == "save-settings":
            self._save_changes()
        elif button_id == "reset-section":
            self._reset_section()
        elif button_id == "add-agent":
            self._add_agent()
        elif button_id == "remove-agent":
            self._remove_agent()

    def _save_changes(self):
        """Read all widget values and push them to the settings object, then save."""
        try:
            # Save regular fields
            for field in self._fields:
                try:
                    value = self._read_widget_value(field)
                    _set_nested(self._settings, field.path, value)
                except Exception:
                    pass  # Skip fields that can't be read

            # Save agent roles if we're on the agents section
            if self._current_section == "agents":
                self._save_agents()

            save_settings(self._settings)
            self.notify("Settings saved successfully.", severity="information")
            self._modified = False

            # Notify app if we have one
            if self._app is not None:
                sync = getattr(self._app, "sync_settings", None)
                if callable(sync):
                    sync()

            self.dismiss(True)
        except Exception as exc:
            self.notify(f"Failed to save settings: {exc}", severity="error")

    def _save_agents(self):
        """Read agent role widgets and update settings.agents."""
        from codeflow.config.settings import AgentRoleEntry

        agents = getattr(self._settings, "agents", None) or []
        for idx in range(len(agents)):
            agent_id = f"agent-{idx}"
            try:
                name_widget = self.query_one(f"#{agent_id}-name", Input)
                agents[idx].name = name_widget.value.strip()

                desc_widget = self.query_one(f"#{agent_id}-desc", Input)
                agents[idx].description = desc_widget.value.strip()

                tools_widget = self.query_one(f"#{agent_id}-tools", Input)
                tools_str = tools_widget.value.strip()
                agents[idx].tools = [t.strip() for t in tools_str.split(",") if t.strip()] if tools_str else None

                turns_widget = self.query_one(f"#{agent_id}-max-turns", Input)
                try:
                    agents[idx].max_turns = int(turns_widget.value) if turns_widget.value else 10
                except ValueError:
                    agents[idx].max_turns = 10

                timeout_widget = self.query_one(f"#{agent_id}-timeout", Input)
                try:
                    agents[idx].timeout = float(timeout_widget.value) if timeout_widget.value else 300.0
                except ValueError:
                    agents[idx].timeout = 300.0

                writes_widget = self.query_one(f"#{agent_id}-writes", Checkbox)
                agents[idx].allow_writes = writes_widget.value

                instr_widget = self.query_one(f"#{agent_id}-instructions", TextArea)
                agents[idx].instructions = instr_widget.text.strip()
            except Exception:
                pass

        self._settings.agents = agents

    def _add_agent(self):
        """Add a new agent role."""
        from codeflow.config.settings import AgentRoleEntry

        if not hasattr(self._settings, "agents") or self._settings.agents is None:
            self._settings.agents = []
        self._settings.agents.append(AgentRoleEntry(name="new-agent", description="New agent role"))
        self._load_section("agents")
        self._modified = True
        self.notify("Added new agent role. Edit fields and Save.", severity="information")

    def _remove_agent(self):
        """Remove the last agent role."""
        agents = getattr(self._settings, "agents", None)
        if not agents:
            self.notify("No agent roles to remove.", severity="warning")
            return
        removed = agents.pop()
        self._load_section("agents")
        self._modified = True
        self.notify(f"Removed agent '{removed.name}'. Save to persist.", severity="warning")

    def _reset_section(self):
        """Reset the current section to defaults."""
        if not self._current_section:
            return

        # Get fresh defaults from a new Settings
        from codeflow.config.settings import Settings

        defaults = Settings()
        section_fields = [f for f in self._fields if f.section_name == self._current_section]
        for field in section_fields:
            default_val = _get_nested(defaults, field.path)
            _set_nested(self._settings, field.path, default_val)

        self._load_section(self._current_section)
        self.notify(
            f"'{_section_title(self._current_section)}' reset to defaults. Save to persist.",
            severity="warning",
        )
        self._modified = True

    async def action_close(self):
        """Close screen."""
        if self._modified:
            self.notify(
                "Unsaved changes. Save first or press Esc again to discard.",
                severity="warning",
            )
            self._modified = False
            return
        self.dismiss(False)
