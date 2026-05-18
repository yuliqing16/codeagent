"""Tests for ModelSelectScreen"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from textual.app import App
from textual.screen import ModalScreen
from textual.widgets import ListView, ListItem, Label, Button, Input, Static

from codeflow.model.client import ModelInfo
from codeflow.tui.screens.model_select import ModelSelectScreen


@pytest.fixture
def mock_model_client():
    client = MagicMock()
    client.api_key = "test-key"
    client.current_model = "test-model"
    client.list_models = AsyncMock(return_value=[
        ModelInfo(id="gpt-4o"),
        ModelInfo(id="gpt-3.5-turbo"),
        ModelInfo(id="claude-3-opus"),
    ])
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


class TestModelSelectScreenWithApp:

    @pytest.mark.asyncio
    async def test_compose_has_search_input(self, mock_settings, mock_model_client):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.model_client.list_models = mock_model_client.list_models
            async with app.run_test() as pilot:
                screen = ModelSelectScreen(app.model_client, on_selected=app.set_current_model)
                app.push_screen(screen)
                await pilot.pause()
                search = screen.query_one("#model-search", Input)
                assert search is not None

    @pytest.mark.asyncio
    async def test_compose_has_list_view(self, mock_settings, mock_model_client):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.model_client.list_models = mock_model_client.list_models
            async with app.run_test() as pilot:
                screen = ModelSelectScreen(app.model_client, on_selected=app.set_current_model)
                app.push_screen(screen)
                await pilot.pause()
                lv = screen.query_one("#model-list", ListView)
                assert lv is not None

    @pytest.mark.asyncio
    async def test_compose_has_cancel_button(self, mock_settings, mock_model_client):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.model_client.list_models = mock_model_client.list_models
            async with app.run_test() as pilot:
                screen = ModelSelectScreen(app.model_client, on_selected=app.set_current_model)
                app.push_screen(screen)
                await pilot.pause()
                btn = screen.query_one("#cancel", Button)
                assert btn is not None

    @pytest.mark.asyncio
    async def test_shows_loading_indicator(self, mock_settings, mock_model_client):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.model_client.list_models = mock_model_client.list_models
            async with app.run_test() as pilot:
                screen = ModelSelectScreen(app.model_client, on_selected=app.set_current_model)
                app.push_screen(screen)
                await pilot.pause()
                loading = screen.query_one("#model-loading", Static)
                assert loading is not None

    @pytest.mark.asyncio
    async def test_loads_models_into_list(self, mock_settings, mock_model_client):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.model_client.list_models = mock_model_client.list_models
            async with app.run_test() as pilot:
                screen = ModelSelectScreen(app.model_client, on_selected=app.set_current_model)
                app.push_screen(screen)
                await pilot.pause()
                await pilot.pause()
                await pilot.pause()
                lv = screen.query_one("#model-list", ListView)
                items = lv.query(ListItem)
                assert len(items) == 3

    @pytest.mark.asyncio
    async def test_search_filters_models(self, mock_settings, mock_model_client):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.model_client.list_models = mock_model_client.list_models
            async with app.run_test() as pilot:
                screen = ModelSelectScreen(app.model_client, on_selected=app.set_current_model)
                app.push_screen(screen)
                await pilot.pause()
                await pilot.pause()
                await pilot.pause()
                lv = screen.query_one("#model-list", ListView)
                assert len(lv.query(ListItem)) == 3

                search = screen.query_one("#model-search", Input)
                search.focus()
                await pilot.pause()
                for ch in "gpt":
                    await pilot.press(ch)
                await pilot.pause()
                await pilot.pause()

                filtered_items = lv.query(ListItem)
                assert len(filtered_items) == 2

    @pytest.mark.asyncio
    async def test_cancel_dismisses_screen(self, mock_settings, mock_model_client):
        with patch('codeflow.tui.app.load_settings', return_value=mock_settings):
            app = CodeFlowApp()
            app.model_client.list_models = mock_model_client.list_models
            async with app.run_test() as pilot:
                screen = ModelSelectScreen(app.model_client, on_selected=app.set_current_model)
                app.push_screen(screen)
                await pilot.pause()
                await pilot.pause()
                btn = screen.query_one("#cancel", Button)
                btn.press()
                await pilot.pause()
                screen_types = [type(s).__name__ for s in app.screen_stack]
                assert "ModelSelectScreen" not in screen_types


from codeflow.tui.app import CodeFlowApp
