import pytest
from textual.app import App

from codeflow.agent.context import ContextManager
from codeflow.collaboration import CollaborationMode
from codeflow.config.settings import Settings, ModelSettings
from codeflow.model.client import OpenAIClient
from codeflow.stats import SessionStats
from codeflow.tools.verify import VerificationStatus
from codeflow.tui.widgets.preview import PreviewWidget
from codeflow.tui.widgets.sidebar import (
    AgentSidebarWidget,
    ChangedFile,
    FileEntryWidget,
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
    stats.record_tool_call("Read", "call-1", 12.5, args={"file_path": "/tmp/a.py"}, result="ok")
    stats.record_tool_call(
        "Bash",
        "call-2",
        30.0,
        is_error=True,
        args={"command": "pytest tests/ -q"},
        result="failed output",
    )
    stats.end_api_call(
        "test-model",
        input_tokens=1000,
        output_tokens=250,
        cached_input_tokens=750,
    )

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
    assert state.recent_tools[0].target == "pytest tests/ -q"
    assert state.recent_tools[0].result_preview == "failed output"
    assert state.failed_tool_calls == 1
    assert state.api_request_count == 1
    assert state.api_input_tokens == 1000
    assert state.api_output_tokens == 250
    assert state.api_cached_input_tokens == 750


def test_sidebar_state_includes_verification_status():
    context = ContextManager(max_tokens=100000)
    verification = VerificationStatus(
        last_status="failed",
        last_command="pytest tests/ -q",
        last_output="failed output",
    )

    state = build_sidebar_state(
        context=context,
        model_client=OpenAIClient("https://api.test.com/v1", "key"),
        settings=Settings(model=ModelSettings(current_model="gpt-4")),
        skills={},
        stats=SessionStats(),
        collaboration_mode=CollaborationMode.BUILD,
        verification_status=verification,
    )

    assert state.verification_status == "failed"
    assert state.verification_command == "pytest tests/ -q"


def test_sidebar_files_mark_changed_files(tmp_path):
    from codeflow.tools.file_ops import BaselineTracker, EditTool, FileReadTool

    file_path = tmp_path / "changed.py"
    file_path.write_text("x = 1\n")
    baseline = BaselineTracker()
    read = FileReadTool(workspace_root=tmp_path, baseline=baseline)
    edit = EditTool(workspace_root=tmp_path, read_tracker=read.read_tracker, baseline=baseline)

    import asyncio

    asyncio.run(read.execute(file_path=str(file_path)))
    asyncio.run(edit.execute(file_path=str(file_path), old_string="x = 1", new_string="x = 2"))

    context = ContextManager(max_tokens=100000)
    context.add_file(str(file_path), file_path.read_text())
    state = build_sidebar_state(
        context=context,
        model_client=OpenAIClient("https://api.test.com/v1", "key"),
        settings=Settings(model=ModelSettings(current_model="gpt-4")),
        skills={},
        stats=SessionStats(),
        collaboration_mode=CollaborationMode.BUILD,
        baseline=baseline,
    )

    assert state.loaded_files[0].status == "changed"


@pytest.mark.asyncio
async def test_sidebar_files_use_runtime_baseline(tmp_path):
    from codeflow.bootstrap import build_runtime

    file_path = tmp_path / "changed.py"
    file_path.write_text("x = 1\n", encoding="utf-8")
    runtime = build_runtime(settings=Settings(), cwd=str(tmp_path))

    read_tool = runtime.tools.get("Read")
    write_tool = runtime.tools.get("Write")
    await read_tool.execute(file_path=str(file_path))
    await write_tool.execute(file_path=str(file_path), content="x = 2\n")

    context = ContextManager(max_tokens=100000)
    context.add_file(str(file_path), file_path.read_text(encoding="utf-8"))
    state = build_sidebar_state(
        context=context,
        model_client=runtime.model_client,
        settings=Settings(model=ModelSettings(current_model="gpt-4")),
        skills={},
        stats=SessionStats(),
        collaboration_mode=CollaborationMode.BUILD,
        baseline=runtime.baseline,
    )

    assert state.loaded_files[0].status == "changed"
    await runtime.model_client.close()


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


def test_changed_files_empty_without_baseline():
    state = build_sidebar_state(
        context=ContextManager(max_tokens=100000),
        model_client=OpenAIClient("https://api.test.com/v1", "key"),
        settings=Settings(model=ModelSettings(current_model="gpt-4")),
        skills={},
        stats=SessionStats(),
        collaboration_mode=CollaborationMode.BUILD,
    )
    assert state.changed_files == []


def test_sidebar_state_can_skip_changed_file_diff_generation(tmp_path, monkeypatch):
    from codeflow.tools.file_ops import BaselineTracker

    file_path = tmp_path / "changed.py"
    file_path.write_text("x = 1\n", encoding="utf-8")
    baseline = BaselineTracker()
    baseline.capture(file_path)
    file_path.write_text("x = 2\n", encoding="utf-8")

    context = ContextManager(max_tokens=100000)
    context.add_file(str(file_path), file_path.read_text(encoding="utf-8"))

    def fail_if_diff_is_built(*args, **kwargs):
        raise AssertionError("diff generation should be skipped")

    monkeypatch.setattr(
        "codeflow.tui.widgets.sidebar.difflib.unified_diff",
        fail_if_diff_is_built,
    )

    state = build_sidebar_state(
        context=context,
        model_client=OpenAIClient("https://api.test.com/v1", "key"),
        settings=Settings(model=ModelSettings(current_model="gpt-4")),
        skills={},
        stats=SessionStats(),
        collaboration_mode=CollaborationMode.BUILD,
        baseline=baseline,
        workspace_root=tmp_path,
        include_changed_files=False,
    )

    assert state.loaded_files[0].status == "changed"
    assert state.changed_files == []


@pytest.mark.asyncio
async def test_changed_files_populated_from_baseline(tmp_path):
    from codeflow.bootstrap import build_runtime

    file_path = tmp_path / "changed.py"
    file_path.write_text("x = 1\n", encoding="utf-8")
    runtime = build_runtime(settings=Settings(), cwd=str(tmp_path))

    read_tool = runtime.tools.get("Read")
    write_tool = runtime.tools.get("Write")
    await read_tool.execute(file_path=str(file_path))
    await write_tool.execute(file_path=str(file_path), content="x = 2\n")

    context = ContextManager(max_tokens=100000)
    context.add_file(str(file_path), file_path.read_text(encoding="utf-8"))
    state = build_sidebar_state(
        context=context,
        model_client=runtime.model_client,
        settings=Settings(model=ModelSettings(current_model="gpt-4")),
        skills={},
        stats=SessionStats(),
        collaboration_mode=CollaborationMode.BUILD,
        baseline=runtime.baseline,
        workspace_root=tmp_path,
    )

    assert len(state.changed_files) >= 1
    cf = state.changed_files[0]
    assert isinstance(cf, ChangedFile)
    assert cf.status == "changed"
    assert cf.rel_path == "changed.py"
    assert "---" in cf.diff
    assert "+++" in cf.diff
    await runtime.model_client.close()


@pytest.mark.asyncio
async def test_sidebar_files_tab_shows_file_entry_widgets(tmp_path):
    class TestApp(App):
        def compose(self):
            yield AgentSidebarWidget()

    async with TestApp().run_test() as pilot:
        sidebar = pilot.app.query_one(AgentSidebarWidget)
        changed = [
            ChangedFile(
                path=str(tmp_path / "a.py"),
                rel_path="a.py",
                status="changed",
                diff="--- a.py\n+++ a.py\n@@ -1 +1 @@\n-old\n+new\n",
            ),
            ChangedFile(
                path=str(tmp_path / "b.py"),
                rel_path="b.py",
                status="created",
                diff="--- /dev/null\n+++ b.py\n@@ -0,0 +1 @@\n+hello\n",
            ),
        ]
        state = SidebarState(changed_files=changed)
        sidebar.update_state(state)
        sidebar.select_tab(SidebarTab.FILES)
        await pilot.pause()

        # Should have file entry widgets rendered
        entries = sidebar.query(FileEntryWidget)
        assert len(entries) == 2

        # Click first entry to expand
        first = entries.first()
        first._expanded = True
        first._render_entry()
        await pilot.pause()

        assert "▾" in str(first.render())

        # Click again to collapse
        first._expanded = False
        first._render_entry()
        await pilot.pause()

        assert "▸" in str(first.render())
