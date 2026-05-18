import pytest
from textual.app import App

from codeflow.agent.context import ContextManager
from codeflow.collaboration import CollaborationMode
from codeflow.config.settings import Settings, ModelSettings
from codeflow.model.client import OpenAIClient
from codeflow.stats import SessionStats
from codeflow.tui.widgets.preview import PreviewWidget
from codeflow.tui.widgets.sidebar import (
    AgentSidebarWidget,
    SidebarState,
    SidebarTab,
    build_sidebar_state,
)


def test_sidebar_state_breaks_down_context_layers():
    context = ContextManager(max_tokens=100000)
    context.add_project_doc("AGENTS.md", "project instructions")
    context.add_file("demo.py", "print('x')\n", last_modified=1)
    context.add_message("user", "hello")

    state = build_sidebar_state(
        context=context,
        model_client=OpenAIClient("https://api.test.com/v1", "key"),
        settings=Settings(model=ModelSettings(current_model="gpt-4")),
        skills={},
        stats=SessionStats(),
        collaboration_mode=CollaborationMode.BUILD,
    )

    assert state.max_tokens == 8192
    assert state.context_layers["System"] > 0
    assert state.context_layers["Project docs"] > 0
    assert state.context_layers["Files"] > 0
    assert state.context_layers["Chat"] > 0
    assert state.loaded_files[0].path == "demo.py"


def test_sidebar_state_summarizes_model_skills_and_activity():
    context = ContextManager(max_tokens=100000)
    client = OpenAIClient("https://api.test.com/v1", "key")
    client.current_model = "test-model"
    stats = SessionStats()
    stats.record_tool_call("Read", "call-1", 12.5)
    stats.record_tool_call("Bash", "call-2", 30.0, is_error=True)
    stats.end_api_call("test-model", input_tokens=1000, output_tokens=250)

    class SkillStub:
        name = "code-review"
        description = "Review code"

        class config:
            trigger_type = "manual"
            as_subagent = False
            allowed_tools = ["Read"]

    state = build_sidebar_state(
        context=context,
        model_client=client,
        settings=Settings(model=ModelSettings(base_url="https://api.test.com/v1")),
        skills={"code-review": SkillStub()},
        stats=stats,
        collaboration_mode=CollaborationMode.PLAN,
    )

    assert state.model_name == "test-model"
    assert state.base_url_host == "api.test.com"
    assert state.mode_label == "Plan"
    assert state.skill_count == 1
    assert state.skills[0].name == "code-review"
    assert state.recent_tools[0].name == "Bash"
    assert state.failed_tool_calls == 1
    assert state.api_request_count == 1
    assert state.api_input_tokens == 1000
    assert state.api_output_tokens == 250


@pytest.mark.asyncio
async def test_agent_sidebar_defaults_to_overview_and_switches_tabs():
    class TestApp(App):
        def compose(self):
            yield AgentSidebarWidget()

    async with TestApp().run_test() as pilot:
        sidebar = pilot.app.query_one(AgentSidebarWidget)
        state = SidebarState(
            current_tokens=4000,
            max_tokens=10000,
            usage_percent=40,
            context_layers={"System": 1000, "Chat": 3000},
            model_name="gpt-4",
            base_url_host="api.test.com",
            mode_label="Build",
        )
        sidebar.update_state(state)
        await pilot.pause()

        assert sidebar.active_tab == SidebarTab.OVERVIEW
        assert "Context" in str(sidebar._body_widget.render())

        sidebar.select_tab(SidebarTab.SKILLS)
        await pilot.pause()

        assert sidebar.active_tab == SidebarTab.SKILLS
        assert "No skills loaded" in str(sidebar._body_widget.render())


@pytest.mark.asyncio
async def test_agent_sidebar_files_tab_embeds_preview_widget():
    class TestApp(App):
        def compose(self):
            yield AgentSidebarWidget()

    async with TestApp().run_test() as pilot:
        sidebar = pilot.app.query_one(AgentSidebarWidget)

        sidebar.show_file("demo.py", "print('x')\n")
        await pilot.pause()

        assert sidebar.active_tab == SidebarTab.FILES
        preview = sidebar.query_one(PreviewWidget)
        assert preview.current_file == "demo.py"
        assert preview._current_content == "print('x')\n"
