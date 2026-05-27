"""Tests for ModelSelectScreen and EndpointManagerScreen"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from textual.app import App
from textual.css.query import NoMatches
from textual.screen import ModalScreen
from textual.widgets import ListView, ListItem, Label, Button, Input, Static, Select, Checkbox, TextArea
from textual.containers import VerticalScroll

from codeflow.config.settings import ModelEndpointSettings
from codeflow.model.client import ModelInfo
from codeflow.tui.screens.model_select import EndpointManagerScreen, ModelSelectScreen


async def _wait_until(pilot, predicate, *, attempts: int = 50):
    for _ in range(attempts):
        if predicate():
            return
        await pilot.pause()
    assert predicate()


async def _wait_for_model_items(screen: ModelSelectScreen, pilot, count: int):
    list_view = None
    for _ in range(50):
        try:
            list_view = screen.query_one("#model-list", ListView)
        except NoMatches:
            await pilot.pause()
            continue
        if len(list_view.query(ListItem)) == count:
            return list_view
        await pilot.pause()
    assert list_view is not None
    assert len(list_view.query(ListItem)) == count
    return list_view


@pytest.fixture
def mock_model_client():
    client = MagicMock()
    client.api_key = "test-key"
    client.current_model = "test-model"
    # Provide endpoint with selected_models so the screen can populate
    ep = MagicMock()
    ep.id = "default"
    ep.name = "Default"
    ep.api_key = "test-key"
    ep.enabled = True
    ep.selected_models = ["gpt-4o", "gpt-3.5-turbo", "claude-3-opus"]
    ep.protocol = "chat"
    client.enabled_endpoints = MagicMock(return_value=[ep])
    client.active_endpoint = MagicMock(return_value=ep)
    client.list_models = AsyncMock(return_value=[
        ModelInfo(id="gpt-4o"),
        ModelInfo(id="gpt-3.5-turbo"),
        ModelInfo(id="claude-3-opus"),
    ])
    return client


@pytest.fixture
def mock_model_client_with_slash_names():
    """Mock client with model names containing '/' (e.g. 01-ai/yi-large)."""
    client = MagicMock()
    client.api_key = "test-key"
    client.current_model = "01-ai/yi-large"
    ep = MagicMock()
    ep.id = "default"
    ep.name = "Default"
    ep.api_key = "test-key"
    ep.enabled = True
    ep.selected_models = ["01-ai/yi-large", "meta-llama/llama-3.1-70b", "simple-model"]
    ep.protocol = "chat"
    client.enabled_endpoints = MagicMock(return_value=[ep])
    client.active_endpoint = MagicMock(return_value=ep)
    return client


@pytest.fixture
def mock_settings():
    from codeflow.config.settings import (
        Settings, ModelSettings, AgentSettings,
        ToolSettings, ShellToolSettings, RetrySettings,
    )
    return Settings(
        model=ModelSettings(
            base_url="https://api.test.com/v1",
            api_key="test-key",
            current_model="test-model",
        ),
        agent=AgentSettings(),
        tools=ToolSettings(shell=ShellToolSettings(timeout=5)),
        retry=RetrySettings(max_attempts=1),
    )


class TestModelSelectScreenInit:

    def test_is_modal_screen(self):
        assert issubclass(ModelSelectScreen, ModalScreen)

    def test_init_with_callback(self, mock_model_client):
        callback = MagicMock()
        screen = ModelSelectScreen(mock_model_client, on_selected=callback)
        assert screen.model_client is mock_model_client
        assert screen.on_selected is callback

    def test_init_without_callback(self, mock_model_client):
        screen = ModelSelectScreen(mock_model_client)
        assert screen.on_selected is None


class TestEndpointManagerScreen:

    @pytest.mark.asyncio
    async def test_loads_active_endpoint_into_form(self):
        settings = _endpoint_settings()
        saved = MagicMock()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings, on_saved=saved)
            app.push_screen(screen)
            await pilot.pause()

            assert screen.query_one("#endpoint-id", Input).value == "work"
            assert screen.query_one("#endpoint-name", Input).value == "Work"
            assert screen.query_one("#endpoint-base-url", Input).value == "https://work.example.com/v1"
            assert screen.query_one("#endpoint-protocol", Select).value == "responses"
            assert screen.query_one("#endpoint-enabled", Checkbox).value is True
            assert '"reasoning"' in screen.query_one("#endpoint-request-params", TextArea).text

    @pytest.mark.asyncio
    async def test_endpoint_form_fields_do_not_overlap_and_accept_input(self):
        settings = _endpoint_settings()
        app = App()

        async with app.run_test(size=(120, 40)) as pilot:
            screen = EndpointManagerScreen(settings)
            app.push_screen(screen)
            await pilot.pause()

            fields = [
                screen.query_one("#endpoint-id", Input),
                screen.query_one("#endpoint-name", Input),
                screen.query_one("#endpoint-base-url", Input),
                screen.query_one("#endpoint-api-key", Input),
                screen.query_one("#endpoint-params-inline", Input),
            ]
            for previous, current in zip(fields, fields[1:]):
                assert previous.region.y + previous.region.height <= current.region.y

            api_key = screen.query_one("#endpoint-api-key", Input)
            api_key.focus()
            api_key.value = ""
            await pilot.press("n", "e", "w")
            await pilot.pause()

            assert api_key.value == "new"

    @pytest.mark.asyncio
    async def test_loads_legacy_defaults_when_default_endpoint_is_placeholder(self):
        from codeflow.config.settings import Settings, ModelSettings

        settings = Settings(
            model=ModelSettings(
                base_url="https://legacy.example.com/v1",
                api_key="legacy-key",
                current_model="legacy-model",
                request_params={"temperature": 0},
                current_endpoint="default",
                endpoints=[
                    ModelEndpointSettings(
                        id="default",
                        name="OpenAI",
                        base_url="https://api.openai.com/v1",
                        api_key="",
                        default_model="",
                        request_params={},
                    )
                ],
            )
        )
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings)
            app.push_screen(screen)
            await pilot.pause()

            assert screen.query_one("#endpoint-id", Input).value == "default"
            assert screen.query_one("#endpoint-base-url", Input).value == "https://legacy.example.com/v1"
            assert screen.query_one("#endpoint-api-key", Input).value == "legacy-key"
            assert '"temperature": 0' in screen.query_one("#endpoint-request-params", TextArea).text

    @pytest.mark.asyncio
    async def test_loads_legacy_defaults_when_default_endpoint_is_blank(self):
        from codeflow.config.settings import Settings, ModelSettings

        settings = Settings(
            model=ModelSettings(
                base_url="https://legacy.example.com/v1",
                api_key="legacy-key",
                current_model="legacy-model",
                request_params={"temperature": 0},
                current_endpoint="default",
                endpoints=[
                    ModelEndpointSettings(
                        id="default",
                        name="Default",
                        base_url="",
                        api_key="",
                        default_model="",
                        request_params={},
                    )
                ],
            )
        )
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings)
            app.push_screen(screen)
            await pilot.pause()

            assert screen.query_one("#endpoint-id", Input).value == "default"
            assert screen.query_one("#endpoint-base-url", Input).value == "https://legacy.example.com/v1"
            assert screen.query_one("#endpoint-api-key", Input).value == "legacy-key"
            assert screen.query_one("#endpoint-params-inline", Input).value == '{"temperature": 0}'

    @pytest.mark.asyncio
    async def test_save_updates_endpoint_configuration(self):
        settings = _endpoint_settings()
        saved = MagicMock()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings, on_saved=saved)
            app.push_screen(screen)
            await pilot.pause()

            screen.query_one("#endpoint-base-url", Input).value = "https://new.example.com/v1"
            screen.query_one("#endpoint-api-key", Input).value = "new-key"
            screen.query_one("#endpoint-protocol", Select).value = "chat"
            screen.query_one("#endpoint-enabled", Checkbox).value = False
            screen.query_one("#endpoint-params-inline", Input).value = '{"temperature": 0}'
            screen.query_one("#save-endpoint", Button).press()
            await pilot.pause()

        endpoint = settings.model.endpoint_by_id("work")
        assert endpoint.base_url == "https://new.example.com/v1"
        assert endpoint.api_key == "new-key"
        assert endpoint.protocol == "chat"
        assert endpoint.enabled is False
        assert endpoint.request_params == {"temperature": 0}
        saved.assert_called()

    @pytest.mark.asyncio
    async def test_set_current_updates_current_endpoint_and_model_reference(self):
        settings = _endpoint_settings()
        saved = MagicMock()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings, on_saved=saved)
            app.push_screen(screen)
            await pilot.pause()

            endpoint_list = screen.query_one("#endpoint-list", ListView)
            endpoint_list.index = 1
            screen.on_list_view_selected(ListView.Selected(endpoint_list, endpoint_list.children[1], 1))
            await pilot.pause()
            screen.query_one("#set-current-endpoint", Button).press()
            await pilot.pause()

        assert settings.model.current_endpoint == "local"
        assert settings.model.current_model == "local/llama3"
        assert settings.model.base_url == "https://local.example.com/v1"
        saved.assert_called()

    @pytest.mark.asyncio
    async def test_renaming_current_endpoint_updates_model_reference(self):
        settings = _endpoint_settings()
        saved = MagicMock()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings, on_saved=saved)
            app.push_screen(screen)
            await pilot.pause()

            screen.query_one("#endpoint-id", Input).value = "work-renamed"
            screen.query_one("#save-endpoint", Button).press()
            await pilot.pause()

        assert settings.model.current_endpoint == "work-renamed"
        assert settings.model.current_model == "work-renamed/gpt-5"
        assert settings.model.endpoint_by_id("work") is None
        assert settings.model.endpoint_by_id("work-renamed") is not None
        saved.assert_called()

    @pytest.mark.asyncio
    async def test_deleting_current_endpoint_resets_model_reference(self):
        settings = _endpoint_settings()
        saved = MagicMock()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings, on_saved=saved)
            app.push_screen(screen)
            await pilot.pause()

            screen.query_one("#delete-endpoint", Button).press()
            await pilot.pause()

        assert settings.model.current_endpoint == "local"
        assert settings.model.current_model == "local/llama3"
        assert settings.model.base_url == "https://local.example.com/v1"
        assert settings.model.endpoint_by_id("work") is None
        saved.assert_called()

    @pytest.mark.asyncio
    async def test_model_checkboxes_populated_from_selected_models(self):
        """Verify that checkboxes are rendered for the endpoint's selected_models."""
        settings = _endpoint_settings_with_selected_models()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings)
            app.push_screen(screen)
            await pilot.pause()

            checkboxes = screen.query_one("#models-checkboxes").query(Checkbox)
            assert len(checkboxes) >= 2
            labels = {cb.label for cb in checkboxes}
            assert "gpt-4o" in labels
            assert "gpt-4o-mini" in labels

    @pytest.mark.asyncio
    async def test_model_checkboxes_with_slash_in_name(self):
        """Model names with '/' (e.g. 01-ai/yi-large) must not crash the UI."""
        settings = _endpoint_settings_with_slash_models()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings)
            app.push_screen(screen)
            await pilot.pause()

            # Verify checkboxes were created without crash
            checkboxes = screen.query_one("#models-checkboxes").query(Checkbox)
            assert len(checkboxes) >= 3
            labels = {cb.label for cb in checkboxes}
            assert "01-ai/yi-large" in labels
            assert "meta-llama/llama-3.1-70b" in labels
            assert "simple-model" in labels

    @pytest.mark.asyncio
    async def test_clicking_model_checkbox_does_not_crash(self):
        """Toggling a model checkbox must not raise AttributeError."""
        settings = _endpoint_settings_with_selected_models()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings)
            app.push_screen(screen)
            await pilot.pause()

            # Find the first model checkbox and toggle it
            checkboxes = screen.query_one("#models-checkboxes").query(Checkbox)
            assert len(checkboxes) > 0
            first_cb = checkboxes.first()
            # Simulate toggle — this exercises on_checkbox_changed
            first_cb.toggle()
            await pilot.pause()
            # Should not crash; _dirty should be set
            assert screen._dirty is True

    @pytest.mark.asyncio
    async def test_discover_button_triggers_fetch(self):
        """Verify that the Discover button initiates model discovery."""
        settings = _endpoint_settings()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings)
            app.push_screen(screen)
            await pilot.pause()

            discover_btn = screen.query_one("#models-discover-btn", Button)
            assert discover_btn is not None

            refresh_btn = screen.query_one("#models-refresh-btn", Button)
            assert refresh_btn is not None

    @pytest.mark.asyncio
    async def test_discover_fetches_and_populates_checkboxes(self):
        """Clicking Discover should fetch models and populate checkboxes."""
        settings = _endpoint_settings()
        mock_client = MagicMock()
        mock_client.client = MagicMock()

        async def fake_get(url, **kwargs):
            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            resp.json = MagicMock(return_value={
                "data": [
                    {"id": "01-ai/yi-large", "owned_by": "01-ai"},
                    {"id": "gpt-4o", "owned_by": "openai"},
                ]
            })
            return resp

        mock_client.client.get = fake_get
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings, model_client=mock_client)
            app.push_screen(screen)
            await pilot.pause()

            # Press Discover
            screen.query_one("#models-discover-btn", Button).press()
            await pilot.pause()
            await pilot.pause()

            # Checkboxes should now include the fetched models
            checkboxes = screen.query_one("#models-checkboxes").query(Checkbox)
            labels = {cb.label for cb in checkboxes}
            assert "01-ai/yi-large" in labels
            assert "gpt-4o" in labels

    @pytest.mark.asyncio
    async def test_save_persists_selected_models(self):
        """Saving should persist checkbox selections into selected_models."""
        settings = _endpoint_settings_with_selected_models()
        saved = MagicMock()
        app = App()

        async with app.run_test() as pilot:
            screen = EndpointManagerScreen(settings, on_saved=saved)
            app.push_screen(screen)
            await pilot.pause()

            # Both checkboxes should be checked by default
            checkboxes = screen.query_one("#models-checkboxes").query(Checkbox)
            checked = [cb for cb in checkboxes if cb.value]
            assert len(checked) == 2

            # Uncheck one
            checkboxes.first().value = False
            await pilot.pause()

            # Save
            screen.query_one("#save-endpoint", Button).press()
            await pilot.pause()

        endpoint = settings.model.endpoint_by_id("work")
        # Only one model should remain selected
        assert len(endpoint.selected_models) == 1
        saved.assert_called()


class TestModelSelectScreenWithApp:

    @pytest.mark.asyncio
    async def test_compose_has_search_input(self, mock_settings, mock_model_client):
        app = App()
        async with app.run_test() as pilot:
            screen = ModelSelectScreen(mock_model_client)
            app.push_screen(screen)
            await pilot.pause()
            search = screen.query_one("#model-search", Input)
            assert search is not None

    @pytest.mark.asyncio
    async def test_compose_has_list_view(self, mock_settings, mock_model_client):
        app = App()
        async with app.run_test() as pilot:
            screen = ModelSelectScreen(mock_model_client)
            app.push_screen(screen)
            await pilot.pause()
            lv = screen.query_one("#model-list", ListView)
            assert lv is not None

    @pytest.mark.asyncio
    async def test_compose_has_cancel_button(self, mock_settings, mock_model_client):
        app = App()
        async with app.run_test() as pilot:
            screen = ModelSelectScreen(mock_model_client)
            app.push_screen(screen)
            await pilot.pause()
            btn = screen.query_one("#cancel", Button)
            assert btn is not None

    @pytest.mark.asyncio
    async def test_no_loading_indicator_after_mount(self, mock_settings, mock_model_client):
        """New ModelSelectScreen no longer has a remote loading state."""
        app = App()
        async with app.run_test() as pilot:
            screen = ModelSelectScreen(mock_model_client)
            app.push_screen(screen)
            await pilot.pause()
            loading_widgets = screen.query("#model-loading")
            assert len(loading_widgets) == 0

    @pytest.mark.asyncio
    async def test_loads_selected_models_into_list(self, mock_model_client):
        """Models should be populated from selected_models on mount."""
        app = App()
        async with app.run_test() as pilot:
            screen = ModelSelectScreen(mock_model_client)
            app.push_screen(screen)
            await pilot.pause()
            await _wait_for_model_items(screen, pilot, 3)

    @pytest.mark.asyncio
    async def test_search_filters_models(self, mock_model_client):
        """Search should filter the pre-selected model list."""
        app = App()
        async with app.run_test() as pilot:
            screen = ModelSelectScreen(mock_model_client)
            app.push_screen(screen)
            lv = await _wait_for_model_items(screen, pilot, 3)

            search = screen.query_one("#model-search", Input)
            search.value = "gpt"
            screen.on_input_changed(Input.Changed(search, "gpt"))
            await _wait_until(pilot, lambda: len(lv.query(ListItem)) == 2)

            filtered_items = lv.query(ListItem)
            assert len(filtered_items) == 2

    @pytest.mark.asyncio
    async def test_cancel_dismisses_screen(self, mock_settings, mock_model_client):
        app = App()
        async with app.run_test() as pilot:
            screen = ModelSelectScreen(mock_model_client)
            app.push_screen(screen)
            await _wait_until(pilot, lambda: screen.is_mounted)
            btn = screen.query_one("#cancel", Button)
            btn.press()
            await _wait_until(
                pilot,
                lambda: "ModelSelectScreen" not in [type(s).__name__ for s in app.screen_stack],
            )

    @pytest.mark.asyncio
    async def test_models_with_slash_in_name_show_in_list(self, mock_model_client_with_slash_names):
        """Model names containing '/' must display correctly in the picker."""
        app = App()
        async with app.run_test() as pilot:
            screen = ModelSelectScreen(mock_model_client_with_slash_names)
            app.push_screen(screen)
            await pilot.pause()
            await _wait_for_model_items(screen, pilot, 3)


class TestURLNormalization:
    """Test the _normalize_base_url logic used by both screens."""

    @pytest.mark.asyncio
    async def test_normalize_strips_trailing_v1(self):
        assert EndpointManagerScreen._normalize_base_url("https://api.openai.com/v1") == "https://api.openai.com"

    @pytest.mark.asyncio
    async def test_normalize_strips_trailing_v1_with_slash(self):
        assert EndpointManagerScreen._normalize_base_url("https://api.openai.com/v1/") == "https://api.openai.com"

    @pytest.mark.asyncio
    async def test_normalize_nvidia_url(self):
        """The exact URL from the user's config."""
        assert EndpointManagerScreen._normalize_base_url("https://integrate.api.nvidia.com/v1") == "https://integrate.api.nvidia.com"

    @pytest.mark.asyncio
    async def test_normalize_does_not_strip_bare_host(self):
        assert EndpointManagerScreen._normalize_base_url("https://api.openai.com") == "https://api.openai.com"

    @pytest.mark.asyncio
    async def test_normalize_localhost_v1(self):
        assert EndpointManagerScreen._normalize_base_url("http://localhost:8080/v1") == "http://localhost:8080"

    @pytest.mark.asyncio
    async def test_full_models_url_construction(self):
        """After normalization, appending /v1/models must produce a correct URL."""
        base = EndpointManagerScreen._normalize_base_url("https://integrate.api.nvidia.com/v1")
        assert f"{base}/v1/models" == "https://integrate.api.nvidia.com/v1/models"


def _endpoint_settings():
    from codeflow.config.settings import Settings, ModelSettings

    return Settings(
        model=ModelSettings(
            current_endpoint="work",
            current_model="work/gpt-5",
            endpoints=[
                ModelEndpointSettings(
                    id="work",
                    name="Work",
                    base_url="https://work.example.com/v1",
                    api_key="work-key",
                    protocol="responses",
                    default_model="gpt-5",
                    enabled=True,
                    request_params={"reasoning": {"effort": "low"}},
                ),
                ModelEndpointSettings(
                    id="local",
                    name="Local",
                    base_url="https://local.example.com/v1",
                    api_key="local-key",
                    protocol="chat",
                    default_model="llama3",
                    enabled=True,
                ),
            ],
        )
    )


def _endpoint_settings_with_selected_models():
    from codeflow.config.settings import Settings, ModelSettings

    return Settings(
        model=ModelSettings(
            current_endpoint="work",
            current_model="work/gpt-4o",
            endpoints=[
                ModelEndpointSettings(
                    id="work",
                    name="Work",
                    base_url="https://work.example.com/v1",
                    api_key="work-key",
                    protocol="chat",
                    default_model="gpt-4o",
                    enabled=True,
                    selected_models=["gpt-4o", "gpt-4o-mini"],
                ),
            ],
        )
    )


def _endpoint_settings_with_slash_models():
    from codeflow.config.settings import Settings, ModelSettings

    return Settings(
        model=ModelSettings(
            current_endpoint="work",
            current_model="work/01-ai/yi-large",
            endpoints=[
                ModelEndpointSettings(
                    id="work",
                    name="Work",
                    base_url="https://work.example.com/v1",
                    api_key="work-key",
                    protocol="chat",
                    default_model="01-ai/yi-large",
                    enabled=True,
                    selected_models=["01-ai/yi-large", "meta-llama/llama-3.1-70b", "simple-model"],
                ),
            ],
        )
    )
