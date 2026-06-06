"""Main TUI application"""

import asyncio
import httpx
import time
from pathlib import Path
from textual.app import App
from textual.dom import NoScreen
from textual.widgets import Header, Footer, Static
from textual.containers import Container
from textual.binding import Binding

from codeflow.collaboration import (
    CollaborationMode,
    get_mode_system_prompts,
    get_plan_mode_decision_fallback,
    is_structured_plan_response,
    todo_result_to_plan_markdown,
)
from codeflow.bootstrap import build_runtime
from codeflow.config import load_settings
from codeflow.config.settings import save_settings
from codeflow.agent.context import ContextManager, Message
from codeflow.agent.history import SessionManager
from codeflow.tui.widgets.chat import ChatWidget, DecisionPrompt, DecisionSelectorWidget
from codeflow.tui.widgets.input import (
    CompletionItem,
    UserInput,
    CommandCompleter,
    InputContainer,
    InputMode,
)
from codeflow.tui.widgets.progress import ProgressPanel
from codeflow.tui.widgets.sidebar import AgentSidebarWidget, SidebarTab, build_sidebar_state
from codeflow.tui.widgets.tool_call import ToolCallWidget
from codeflow.tui.widgets.subagent import SubAgentWidget
from codeflow.agent.subagent.types import SubAgentEvent, SubAgentResult
from codeflow.tui.screens.model_select import EndpointManagerScreen, ModelSelectScreen
from codeflow.tui.screens.settings import SettingScreen
from codeflow.commands.setup import build_builtin_command_registry
from codeflow.commands.base import CommandAction
from codeflow.commands.service import CommandService
from codeflow import debug as debug_module
from codeflow.stats import get_stats
from codeflow.project_context import load_project_docs_into_context
from codeflow.input_history import InputHistoryStore


class CodeFlowApp(App):
    """CodeFlow TUI Application"""
    PRINT_EXIT_REPORT = False
    AUTO_FOCUS = "UserInput"
    STREAM_FLUSH_INTERVAL = 0.05
    SESSION_COMPLETION_CACHE_TTL = 2.0
    MAX_SYNC_FILE_LINES = 2000
    
    CSS = """
    Screen {
        layout: vertical;
        background: #0b0f14;
    }

    Header {
        background: #0b0f14;
        color: #7b8798;
        border: none;
        height: 1;
    }

    Footer {
        background: #0b0f14;
        color: #738195;
        border: none;
    }

    #main-container {
        layout: horizontal;
        height: 1fr;
        padding: 1 2 0 2;
        background: #0b0f14;
    }

    #main-container.narrow-mode {
        padding: 1 1 0 1;
    }

    #chat-panel {
        width: 3fr;
        min-width: 0;
        padding: 0 2 0 0;
        background: transparent;
        border: none;
        overflow-y: auto;
    }

    #main-container.narrow-mode #chat-panel {
        width: 1fr;
        padding-right: 0;
    }

    #preview-panel {
        width: 44;
        min-width: 36;
        max-width: 48;
        background: #111827;
        border: round #1f2937;
        padding: 0;
    }

    #progress-panel {
        display: none;
    }

    .side-panel-hidden {
        display: none;
    }

    .activity-panel-hidden {
        display: none;
    }
    
    /* Markdown widget styling */
    Markdown {
        background: transparent;
        color: #d6deeb;
    }
    
    MarkdownH1 {
        text-style: bold;
        color: #f2f5f9;
        margin-top: 0;
        margin-bottom: 0;
    }
    
    MarkdownH2 {
        text-style: bold;
        color: #f2f5f9;
        margin-top: 0;
        margin-bottom: 0;
    }
    
    MarkdownH3 {
        text-style: bold;
        margin-top: 0;
        margin-bottom: 0;
    }
    
    MarkdownParagraph {
        margin-bottom: 0;
    }
    
    MarkdownFence {
        background: #0f1723;
        margin: 0 0 1 0;
        padding: 0 1;
    }
    
    MarkdownBlockQuote {
        background: #0f1723;
        border-left: thick #375a7f;
        margin: 0 0 1 0;
        padding: 0 1;
    }
    
    MarkdownBulletList, MarkdownOrderedList {
        margin-left: 2;
    }
    
    MarkdownTable {
        margin: 1;
    }
    """
    
    BINDINGS = [
        Binding("escape", "cancel_operation", "Cancel"),
        Binding("ctrl+d", "quit", "Quit", show=False),
        Binding("shift+tab", "cycle_collaboration_mode", show=False, priority=True),
    ]
    
    NARROW_SCREEN_THRESHOLD = 80
    
    def __init__(self, debug: bool = False, continue_last: bool = False):
        super().__init__()
        self._debug_mode = debug
        self._continue_last = continue_last
        self._narrow_mode = False
        self.collaboration_mode = CollaborationMode.BUILD
        self.settings = load_settings()
        self.session_manager = SessionManager()
        self.session_manager.set_default_cwd(str(Path.cwd()))
        self._history_store = InputHistoryStore.get_store()
        self._tool_call_widgets: dict[str, ToolCallWidget] = {}
        self._subagent_widgets: dict[str, SubAgentWidget] = {}
        self._pending_user_question_future: asyncio.Future[str | list[str]] | None = None
        self._on_user_question = self._handle_user_question
        runtime = build_runtime(
            settings=self.settings,
            cwd=str(Path.cwd()),
            context=ContextManager(max_tokens=self.settings.get_max_context_tokens()),
            on_stream=self._on_stream,
            on_tool_start=self._on_tool_start,
            on_tool_end=self._on_tool_end,
            on_subagent=self._on_subagent,
            on_subagent_event=self._on_subagent_event,
            on_context_compressed=self._on_context_compressed,
            on_user_question=self._on_user_question,
            on_collaboration_mode_change=self._on_agent_collaboration_mode_change,
        )
        self.model_client = runtime.model_client
        self.tools = runtime.tools
        self.agent = runtime.agent
        self.baseline = runtime.baseline
        self.command_ui = "tui"
        self._pending_command: tuple[object, str] | None = None
        self._init_commands()
        self._stream_buffer = ""
        self._thinking_buffer = ""
        self._full_response = ""
        self._current_request_todo_result: str | None = None
        self._thinking_started = False
        self._streaming_started = False
        self._is_running = False
        self._current_request_task: asyncio.Task | None = None
        self._command_tasks: set[asyncio.Task] = set()
        self._shell_command_tasks: set[asyncio.Task] = set()
        self._stream_flush_scheduled = False
        self._session_completion_cache: tuple[float, list[CompletionItem]] | None = None

    def set_current_model(self, model_id: str):
        """Synchronize selected model across settings, client, and context budget."""
        self.settings.model.set_current_model(model_id)
        self.sync_model_client_from_settings()
        self.agent.context.max_tokens = self.settings.get_max_context_tokens()

        session = self.session_manager.get_current_session()
        if session is not None:
            session.model = self.settings.model.current_model

        if self.is_running:
            input_container = self.query_one("#input-container", InputContainer)
            status_bar = input_container.get_status_bar()
            status_bar.update_context(
                self.agent.context.count_rendered_tokens(),
                self.settings.get_max_context_tokens(),
            )
        self._refresh_sidebar()

    def sync_model_client_from_settings(self):
        """Apply model endpoint settings to the live API client."""
        self.settings.model.sync_active_endpoint()
        self.model_client.configure_endpoints(
            self.settings.model.endpoints,
            current_endpoint=self.settings.model.current_endpoint,
        )
        self.model_client.current_model = self.settings.model.current_model

    def resume_session(self, session_id: str) -> bool:
        """Restore a saved session into both UI and agent context."""
        session = self.session_manager.load_session(session_id)
        if session is None:
            return False

        chat = self.query_one("#chat-panel", ChatWidget)
        chat.clear()
        self.agent.context.clear()
        self.session_manager.restore_to_context(self.agent.context)

        for message in session.messages:
            chat.add_message(message.role, message.content)

        self._tool_call_widgets.clear()
        self._subagent_widgets.clear()
        self._stream_buffer = ""
        self._thinking_buffer = ""
        self._full_response = ""
        self._current_request_todo_result = None
        self._thinking_started = False
        self._streaming_started = False
        self._pending_command = None

        if session.model:
            self.set_current_model(session.model)

        input_container = self.query_one("#input-container", InputContainer)
        status_bar = input_container.get_status_bar()
        status_bar.update_context(
            self.agent.context.count_rendered_tokens(),
            self.settings.get_max_context_tokens(),
        )
        self._refresh_sidebar()
        return True

    def _sync_file_context_from_tool(self, name: str, args: dict, is_error: bool, result: str = ""):
        if is_error:
            return

        file_path = args.get("file_path")
        if not file_path:
            # ReadBatch uses file_paths (plural); sync each file separately.
            if name == "ReadBatch":
                file_paths = args.get("file_paths", [])
                for fp in file_paths:
                    self._sync_file_context_from_tool(
                        "Read", {"file_path": fp}, is_error, result
                    )
            return

        path = Path(file_path)
        if name in ("Read", "ReadBatch"):
            if not path.exists():
                return
            try:
                content = self._read_limited_file_content(path)
            except (OSError, UnicodeDecodeError):
                return
        elif name == "Write":
            content = args.get("content", "")
            content = self._limit_synced_file_content(content)
        else:
            return

        try:
            last_modified = path.stat().st_mtime if path.exists() else 0.0
        except OSError:
            last_modified = 0.0
        self.agent.context.add_file(str(path), content, last_modified)
        if not self.session_manager.get_current_session():
            self.session_manager.create_session(model=self.model_client.current_model, cwd=str(Path.cwd()))
        self.session_manager.add_file(str(path), content, last_modified)
        self.show_file_preview(str(path), content)

    def _read_limited_file_content(self, path: Path) -> str:
        """Read only the file prefix needed for TUI-side context and preview."""
        lines: list[str] = []
        truncated = False
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if line_number > self.MAX_SYNC_FILE_LINES:
                    truncated = True
                    break
                lines.append(line)

        content = "".join(lines)
        if not truncated:
            return content
        if content and not content.endswith("\n"):
            content += "\n"
        return (
            content
            + f"... context truncated after {self.MAX_SYNC_FILE_LINES} lines "
            + "(more lines hidden)"
        )

    def _limit_synced_file_content(self, content: str) -> str:
        """Keep TUI-side file context and preview bounded for large files."""
        lines = content.splitlines()
        if len(lines) <= self.MAX_SYNC_FILE_LINES:
            return content
        displayed = lines[: self.MAX_SYNC_FILE_LINES]
        displayed.append(
            f"... context truncated after {self.MAX_SYNC_FILE_LINES} lines "
            f"({len(lines) - self.MAX_SYNC_FILE_LINES} more lines hidden)"
        )
        return "\n".join(displayed)
    
    def _init_commands(self):
        """Initialize command registry"""
        self.command_registry = build_builtin_command_registry(cwd=Path.cwd(), agent=self.agent)
        self.command_service = CommandService(self.command_registry)
    
    def _on_subagent(self, task_id: str, status: str):
        """Handle subagent progress (legacy callback)."""
        pass

    def _on_subagent_event(self, event: SubAgentEvent):
        """Schedule real-time subagent UI updates on Textual's message loop."""
        self._schedule_ui_update(self._apply_subagent_event, event)

    def _apply_subagent_event(self, event: SubAgentEvent):
        """Handle real-time subagent events and update TUI."""
        chat = self.query_one("#chat-panel", ChatWidget)
        status_bar = self.query_one("#input-container", InputContainer).get_status_bar()
        task_id = event.task_id
        event_type = event.event_type

        if event_type == "started":
            widget = SubAgentWidget(
                task_id=task_id,
                description=event.description,
                subagent_type=event.subagent_type,
                max_turns=event.data.get("max_turns", 3),
            )
            self._subagent_widgets[task_id] = widget
            chat.add_subagent_card(widget)
            status_bar.on_subagent_started(
                description=event.description[:40] if event.description else "",
            )

        elif task_id in self._subagent_widgets:
            widget = self._subagent_widgets[task_id]

            if event_type == "turn":
                turn = event.data.get("turn", 0)
                widget.update_status(
                    "running",
                    turn=turn,
                )
                status_bar.on_subagent_progress(
                    f"{event.description[:25]} turn {turn}" if event.description else f"turn {turn}",
                )

            elif event_type == "tool_start":
                name = event.data.get("name", "")
                target = event.data.get("target", "")
                call_id = event.data.get("call_id", "")
                widget.add_tool_event(name, call_id, target=target, status="running")
                target_part = f" {target[:20]}" if target else ""
                status_bar.on_subagent_progress(
                    f"{event.description[:20]}: {name}{target_part}" if event.description else f"{name}{target_part}",
                )

            elif event_type == "streaming":
                content = event.data.get("content", "")
                if content:
                    widget.add_content(content)

            elif event_type == "tool_end":
                name = event.data.get("name", "")
                is_error = event.data.get("is_error", False)
                call_id = event.data.get("call_id", "")
                target = event.data.get("target", "")
                widget.add_tool_event(
                    name,
                    call_id,
                    target=target,
                    is_error=is_error,
                    status="error" if is_error else "success",
                )

            elif event_type == "completed":
                widget.update_status(
                    "completed",
                    result_preview=event.data.get("result_preview", ""),
                )
                if task_id in self._subagent_widgets:
                    del self._subagent_widgets[task_id]
                status_bar.on_subagent_completed()

            elif event_type in ("error", "timeout"):
                widget.update_status(
                    event_type,
                    error=event.data.get("error", ""),
                )
                if task_id in self._subagent_widgets:
                    del self._subagent_widgets[task_id]
                status_bar.on_subagent_completed()

            elif event_type == "cancelled":
                widget.update_status("cancelled")
                if task_id in self._subagent_widgets:
                    del self._subagent_widgets[task_id]
                status_bar.on_subagent_completed()

        self._refresh_sidebar()

    def _on_context_compressed(self, summary: str):
        """Persist compression summary in the active session."""
        if not self.session_manager.get_current_session():
            self.session_manager.create_session(model=self.model_client.current_model or "", cwd=str(Path.cwd()))
        detailed_summary = self.agent.context.conversation_layer.detailed_summary or ""
        self.session_manager.set_summary(summary, detailed_summary)
        self.session_manager.save_session()
        self._schedule_ui_update(self._refresh_sidebar)

    def _on_agent_collaboration_mode_change(self, mode: CollaborationMode):
        """Synchronize model-initiated mode changes into the visible TUI state."""
        self.collaboration_mode = mode
        self._schedule_ui_update(self._apply_agent_collaboration_mode_change, mode)

    def _apply_agent_collaboration_mode_change(self, mode: CollaborationMode):
        """Apply a model-initiated mode change to visible widgets."""
        try:
            input_container = self.query_one("#input-container", InputContainer)
            input_container.set_collaboration_mode(mode)
            self._refresh_sidebar()
        except Exception:
            return

    async def _handle_user_question(self, questions: list[dict]) -> list[dict]:
        """Render tool-driven questions and wait for user choices."""
        answers: list[dict] = []

        for question in questions:
            options_raw = question.get("options", [])
            options = [
                str(opt.get("label", ""))
                for opt in options_raw
                if opt.get("label")
            ]
            descriptions = [
                str(opt.get("description", ""))
                for opt in options_raw
                if opt.get("label")
            ]
            prompt = DecisionPrompt(
                title=str(question.get("question") or question.get("header") or "Question"),
                options=options or ["Continue"],
                descriptions=descriptions if any(descriptions) else None,
                custom_option_label="Other...",
                multiple=bool(question.get("multiple", False)),
            )
            future: asyncio.Future[str | list[str]] = asyncio.get_running_loop().create_future()
            self._pending_user_question_future = future
            self._schedule_ui_update(self._show_user_question_prompt, prompt)
            try:
                answer = await future
            finally:
                if self._pending_user_question_future is future:
                    self._pending_user_question_future = None
            answers.append({
                "header": question.get("header", ""),
                "answers": answer if isinstance(answer, list) else [answer],
            })

        return answers

    def _show_user_question_prompt(self, prompt: DecisionPrompt) -> None:
        """Show a pending user question from the UI message loop."""
        try:
            chat = self.query_one("#chat-panel", ChatWidget)
            chat.show_decision_prompt(prompt)
        except Exception:
            if self._pending_user_question_future is not None and not self._pending_user_question_future.done():
                self._pending_user_question_future.set_result("Continue")
    
    def compose(self):
        yield Header()
        with Container(id="main-container"):
            yield ChatWidget(id="chat-panel", classes="main-stage")
            yield ProgressPanel(id="progress-panel", classes="activity-panel-hidden")
            yield AgentSidebarWidget(id="preview-panel", classes="side-panel preview-sidebar")
        yield InputContainer(self.command_registry, history_store=self._history_store, id="input-container")
    
    def on_mount(self):
        """Initialize layout based on screen size"""
        self._update_layout_for_screen_size()
        
        # Initialize status bar context display
        input_container = self.query_one("#input-container", InputContainer)
        input_container.set_collaboration_mode(self.collaboration_mode)
        status_bar = input_container.get_status_bar()
        current_tokens = self.agent.context.count_rendered_tokens()
        status_bar.update_context(current_tokens, self.settings.get_max_context_tokens())
        status_bar.update_verification(getattr(self.agent.verification_status, "last_status", "not_run"))
        self._refresh_sidebar()
        self.call_after_refresh(self._focus_input)

        # If -c was passed, restore the last session for this directory
        if self._continue_last:
            self.call_after_refresh(self._restore_last_session)

    def _focus_input(self):
        """Keep the main chat input ready for direct typing."""
        try:
            if any(screen.is_modal for screen in self.screen_stack[1:]):
                return
            decision_widgets = list(self.query(DecisionSelectorWidget))
            if decision_widgets:
                return
            self.query_one(UserInput).focus()
        except Exception:
            pass

    async def _restore_last_session(self):
        """Restore the last conversation session for the current working directory.

        Triggered by ``-c`` / ``--continue-last``.
        """
        self._continue_last = False  # Only fire once
        cwd = str(Path.cwd())
        session_id = self.session_manager.find_last_session_for_cwd(cwd)
        if not session_id:
            self.notify("No previous session found for this directory")
            return
        if self.resume_session(session_id):
            session = self.session_manager.get_current_session()
            title = getattr(session, "title", "") or session_id
            self.notify(f"Resumed session: {title}")
        else:
            self.notify(f"Failed to resume session {session_id}")
    
    async def on_event(self, event):
        """Handle events, suppressing NoScreen errors during shutdown."""
        try:
            await super().on_event(event)
        except NoScreen:
            pass

    def on_resize(self):
        """Handle terminal resize events"""
        self._update_layout_for_screen_size()
    
    def _update_layout_for_screen_size(self):
        """Update layout based on screen width"""
        width = self.size.width
        narrow_mode = width < self.NARROW_SCREEN_THRESHOLD
        
        if narrow_mode == self._narrow_mode:
            return
        
        self._narrow_mode = narrow_mode
        main_container = self.query_one("#main-container")
        preview_panel = self.query_one("#preview-panel", AgentSidebarWidget)
        
        if narrow_mode:
            main_container.add_class("narrow-mode")
            preview_panel.add_class("side-panel-hidden")
        else:
            main_container.remove_class("narrow-mode")
            preview_panel.remove_class("side-panel-hidden")
    
    def _on_stream(self, content: str):
        self._stream_buffer += content
        if not content.startswith("\n["):
            self._full_response += content

    def _schedule_ui_update(self, callback, *args) -> None:
        """Run a UI mutation on Textual's event loop when available."""
        try:
            self.call_later(callback, *args)
        except Exception:
            return
    
    def _on_tool_start(self, name: str, args: dict, call_id: str):
        """Schedule tool call start UI work."""
        self._schedule_ui_update(self._apply_tool_start, name, args, call_id)

    def _apply_tool_start(self, name: str, args: dict, call_id: str):
        """Handle tool call start with status bar"""
        chat = self.query_one("#chat-panel", ChatWidget)
        input_container = self.query_one("#input-container", InputContainer)
        status_bar = input_container.get_status_bar()
        
        # Finalize any current streaming content before adding tool call
        chat.finish_streaming()
        
        # Reset buffers and flags for new content section after tool call
        self._stream_buffer = ""
        self._thinking_buffer = ""
        self._thinking_started = False
        self._streaming_started = False
        
        # Add tool call widget
        widget = ToolCallWidget(call_id=call_id, tool_name=name, args=args)
        self._tool_call_widgets[call_id] = widget
        chat.add_tool_call(widget)
        
        # Update status bar
        status_bar.update_status("tool_call")
        status_bar.update_operation(f"Tool: {name}")
        
        # Add to ProgressPanel
        progress_panel = self.query_one("#progress-panel", ProgressPanel)
        progress_panel.add_running(call_id, name)
        self._refresh_sidebar()
    
    def _on_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
        """Schedule tool call end UI work."""
        self._schedule_ui_update(self._apply_tool_end, name, result, elapsed_ms, call_id)

    def _apply_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
        """Handle tool call end"""
        is_error = result.lower().startswith("error")
        args: dict = {}

        # Update ToolCallWidget
        if call_id in self._tool_call_widgets:
            widget = self._tool_call_widgets[call_id]
            args = widget.args
            widget.set_result(result, elapsed_ms, is_error=is_error)
            del self._tool_call_widgets[call_id]

        # Update ProgressPanel
        progress = self.query_one("#progress-panel", ProgressPanel)
        progress.mark_done(call_id, result, elapsed_ms, is_error=is_error)

        self._sync_file_context_from_tool(name, args, is_error, result)
        if name == "TodoWrite" and not is_error:
            self._current_request_todo_result = result
            chat = self.query_one("#chat-panel", ChatWidget)
            chat.show_plan_update(
                todo_result_to_plan_markdown(result),
                title="Updated Plan",
                render_as_tree=True,
            )

        # Update context token count and reset status bar
        input_container = self.query_one("#input-container", InputContainer)
        status_bar = input_container.get_status_bar()
        status_bar.update_context(
            self.agent.context.count_rendered_tokens(
                pending_messages=[Message(role="tool", content=result, tool_call_id=call_id)]
            ),
            self.settings.get_max_context_tokens(),
        )

        # After a tool finishes, switch the status bar back to "thinking"
        # so it does not keep showing the completed tool's name while the
        # agent is waiting for the next API response.  The next API stream
        # will update the status to "streaming" when content arrives, or
        # the next on_tool_start will set it back to "tool_call".
        status_bar.update_status("thinking")
        status_bar.update_operation("Thinking...")

        if name == "Verify":
            status_bar.update_verification(
                getattr(self.agent.verification_status, "last_status", "not_run")
            )

        # Record tool call stats
        stats = get_stats()
        stats.record_tool_call(
            name,
            call_id,
            elapsed_ms,
            is_error=is_error,
            args=args,
            result=result,
        )
        self._refresh_sidebar()
    
    def action_select_model(self):
        """Open model selection dialog"""
        self.push_screen(ModelSelectScreen(self.model_client, on_selected=self._on_model_selected))

    def _on_model_selected(self, model_id: str):
        """Persist model choices made through the modal picker."""
        self.set_current_model(model_id)
        save_settings(self.settings)

    def action_manage_endpoints(self):
        """Open endpoint management dialog."""
        self.push_screen(
            EndpointManagerScreen(
                self.settings,
                model_client=self.model_client,
                on_saved=self._on_endpoints_saved,
            )
        )

    def _on_endpoints_saved(self):
        self.sync_model_client_from_settings()
        save_settings(self.settings)
        self.agent.context.max_tokens = self.settings.get_max_context_tokens()
        self._refresh_sidebar()

    def sync_settings(self):
        """Re-apply settings after edits from SettingScreen."""
        self.agent.context.max_tokens = self.settings.get_max_context_tokens()
        self._refresh_sidebar()
    
    def action_manage_skills(self):
        """Show available skills"""
        skills = self.agent.list_skills()
        if skills:
            skill_list = "\n".join(f"- {name}" for name in skills)
            self.notify(f"Available skills:\n{skill_list}")
        else:
            self.notify("No skills loaded")

    def action_cycle_collaboration_mode(self):
        """Cycle between build and plan collaboration modes."""
        self.agent.set_collaboration_mode(self.collaboration_mode.next_mode())
        self.collaboration_mode = self.agent.collaboration_mode
        input_container = self.query_one("#input-container", InputContainer)
        input_container.set_collaboration_mode(self.collaboration_mode)
        self._refresh_sidebar()
        self._focus_input()
    
    def copy_to_clipboard(self, text: str) -> None:
        """Copy text to both Textual's internal clipboard *and* the system clipboard.

        Textual's default only stores in ``self._clipboard`` which is invisible to
        other applications.  We also push to the OS clipboard (Wayland / X11 /
        macOS) so that the user can paste into any external program.
        """
        super().copy_to_clipboard(text)
        try:
            from codeflow.utils.clipboard import copy_to_clipboard
            copy_to_clipboard(text)
        except Exception:
            pass

    def action_cancel_operation(self):
        """Cancel the currently running operation."""
        if not self._is_running:
            return
        
        self.agent.cancel()
        if self._current_request_task is not None and not self._current_request_task.done():
            self._current_request_task.cancel()
        self._is_running = False
        
        # Update status bar
        try:
            input_container = self.query_one("#input-container", InputContainer)
            status_bar = input_container.get_status_bar()
            status_bar.update_status("cancelled")
            status_bar.update_operation("Cancelled")
            status_bar.stop()
        except Exception:
            pass
        
        # Show cancellation message in chat
        chat = self.query_one("#chat-panel", ChatWidget)
        chat.finish_streaming()
        chat.add_message("system", "\nOperation cancelled")
        self._focus_input()
    
    def action_clear_context(self):
        """Clear conversation context and start new session"""
        chat = self.query_one("#chat-panel", ChatWidget)
        preview = self.query_one("#preview-panel", AgentSidebarWidget)
        progress = self.query_one("#progress-panel", ProgressPanel)
        chat.clear()
        preview.clear()
        progress.clear()
        self.agent.context.clear()
        self._tool_call_widgets.clear()
        self._pending_command = None
        
        # Update context usage to 0 in status bar
        input_container = self.query_one("#input-container", InputContainer)
        status_bar = input_container.get_status_bar()
        status_bar.update_context(
            self.agent.context.count_rendered_tokens(),
            self.settings.get_max_context_tokens(),
        )
        
        # Save current session and start new one
        if self.session_manager.get_current_session():
            self.session_manager.save_session()
        self.session_manager.create_session(model=self.model_client.current_model, cwd=str(Path.cwd()))
        
        self.notify("Context cleared, new session started")
        self._refresh_sidebar()
        self._focus_input()
    
    def _refresh_sidebar(self):
        """Refresh the right-side agent sidebar from the current runtime state."""
        if not self.is_mounted:
            return
        try:
            sidebar = self.query_one("#preview-panel", AgentSidebarWidget)
            progress = self.query_one("#progress-panel", ProgressPanel)
            running_tools = [
                name
                for name, _start_time in getattr(progress, "_running_tools", {}).values()
            ]
            active_subagent_descs = [
                w._description[:40] for w in self._subagent_widgets.values() if w._description
            ]
            sidebar.update_state(
                build_sidebar_state(
                    context=self.agent.context,
                    model_client=self.model_client,
                    settings=self.settings,
                    skills=self.agent.skills.skills,
                    stats=get_stats(),
                    collaboration_mode=self.collaboration_mode,
                    running_tools=running_tools,
                    verification_status=getattr(self.agent, "verification_status", None),
                    baseline=self.baseline,
                    active_subagents=len(self._subagent_widgets),
                    subagent_descriptions=active_subagent_descs,
                    workspace_root=Path.cwd(),
                    include_changed_files=sidebar.active_tab == SidebarTab.FILES,
                )
            )
        except Exception:
            return

    def show_file_preview(self, path: str, content: str):
        """Display a file in the preview panel"""
        preview = self.query_one("#preview-panel", AgentSidebarWidget)
        preview.show_file(path, content)
        self._refresh_sidebar()

    def on_sidebar_tab_button_selected(self, event) -> None:
        """Refresh expensive file-change state only when the Files tab is opened."""
        if getattr(event, "tab", None) == SidebarTab.FILES:
            self.call_after_refresh(self._refresh_sidebar)
    
    async def _submit_prompt_message(
        self,
        user_text: str,
        collaboration_mode: CollaborationMode | None = None,
        allowed_tools: set[str] | None = None,
        model: str | None = None,
        as_subagent: bool = False,
        subagent_type: str | None = None,
        allow_writes: bool | None = None,
    ):
        chat = self.query_one("#chat-panel", ChatWidget)
        input_container = self.query_one("#input-container", InputContainer)
        status_bar = input_container.get_status_bar()
        user_text = user_text.strip()
        request_mode = collaboration_mode or self.collaboration_mode
        original_model = self.model_client.current_model
        
        if not user_text:
            return

        if self._pending_command is not None:
            command, original_name = self._pending_command
            try:
                result = await self.command_service.continue_command(
                    command,
                    self,
                    user_text,
                )
                await self._render_command_result(command, original_name, result)
                if result.require_input:
                    self._pending_command = (command, original_name)
                else:
                    self._pending_command = None
                    if original_name in ("auth", "model"):
                        save_settings(self.settings)
                return
            except Exception as e:
                from codeflow import debug
                debug.log_error(e, f"Error executing pending command: {original_name}")
                try:
                    chat.add_message("system", f"Command error: {str(e)}")
                except Exception:
                    pass
                self._pending_command = None
                return
        
        # Ensure session exists
        if not self.session_manager.get_current_session():
            self.session_manager.create_session(model=self.model_client.current_model, cwd=str(Path.cwd()))
        
        chat.add_message("user", user_text)
        self.session_manager.add_message("user", user_text)
        
        if not self.model_client.api_key:
            chat.add_message("system", "Error: No API key configured. Set OPENAI_API_KEY environment variable.")
            return
        
        if model:
            self.set_current_model(model)

        if not self.model_client.current_model:
            chat.add_message("system", "Error: No model selected. Press 'M' to select a model.")
            return
        
        # Initialize status bar
        self._thinking_started = False
        self._streaming_started = False

        # Reset buffers
        self._stream_buffer = ""
        self._thinking_buffer = ""
        self._full_response = ""
        self._current_request_todo_result = None
        response_content_buffer = ""

        extra_system_prompts = get_mode_system_prompts(request_mode)
        input_tokens = self.agent.context.count_rendered_tokens(
            pending_messages=[Message(role="user", content=user_text)],
            extra_system_prompts=extra_system_prompts,
        )
        
        # Update context usage to reflect what is being sent
        status_bar.update_context(input_tokens, self.settings.get_max_context_tokens())

        try:
            # Start thinking state
            status_bar.start("thinking", "Thinking...")

            if as_subagent:
                subagent_kwargs = {
                    "collaboration_mode": request_mode,
                    "allowed_tools": allowed_tools,
                    "subagent_type": subagent_type,
                }
                if allow_writes is not None:
                    subagent_kwargs["allow_writes"] = allow_writes
                if model is not None:
                    subagent_kwargs["model"] = model
                response_content_buffer = await self.agent.run_command_subagent(
                    user_text,
                    **subagent_kwargs,
                )
                self._streaming_started = True
                status_bar.update_status("streaming")
                status_bar.update_operation("SubAgent complete")
            else:
                async for chunk in self.agent.process(
                    user_text,
                    collaboration_mode=request_mode,
                    allowed_tools=allowed_tools,
                ):
                    # Handle reasoning/thinking content
                    if chunk.reasoning_content:
                        if not self._thinking_started:
                            self._thinking_started = True
                        self._thinking_buffer += chunk.reasoning_content
                        if request_mode is not CollaborationMode.PLAN:
                            streaming = chat.ensure_streaming()
                            streaming.append_thinking(chunk.reasoning_content)
                            self._schedule_stream_flush()

                    # Handle main content
                    if chunk.content:
                        response_content_buffer += chunk.content
                        if not self._streaming_started:
                            self._streaming_started = True
                            status_bar.update_status("streaming")
                            status_bar.update_operation("Planning..." if request_mode is CollaborationMode.PLAN else "Responding...")
                        if request_mode is not CollaborationMode.PLAN:
                            streaming = chat.ensure_streaming()
                            streaming.append_content(chunk.content)
                            self._schedule_stream_flush()
            
            # Finalize
            if as_subagent:
                self._full_response = response_content_buffer
                if self._full_response:
                    chat.add_message("assistant", self._full_response)
            elif request_mode is not CollaborationMode.PLAN:
                chat.finish_streaming()
            else:
                self._full_response = self._normalize_plan_mode_response(response_content_buffer)
                self._replace_last_assistant_context_message(self._full_response)
                if self._full_response:
                    chat.add_message("assistant", self._full_response)
            status_bar.stop()

            # Update context usage
            current_tokens = self.agent.context.count_rendered_tokens()
            max_tokens = self.settings.get_max_context_tokens()
            status_bar.update_context(current_tokens, max_tokens)

            # Save to session
            if self._full_response:
                self.session_manager.add_message("assistant", self._full_response)
                self.session_manager.save_session()

        except asyncio.CancelledError:
            status_bar.stop()
            chat.finish_streaming()
            raise
        except httpx.TimeoutException as e:
            from codeflow import debug
            debug.log_error(e, "API timeout in user input message processing")
            status_bar.stop()
            chat.finish_streaming()
            chat.add_message(
                "system",
                "⚠ API 请求超时。模型响应时间过长，可能是网络波动或服务端繁忙。你可以重新发送消息继续对话。"
            )
        except Exception as e:
            from codeflow import debug
            debug.log_error(e, "Error in user input message processing")
            status_bar.stop()
            chat.finish_streaming()
            chat.add_message("system", f"Error: {str(e)}")
        finally:
            self._refresh_sidebar()
            if model and original_model and self.model_client.current_model != original_model:
                self.set_current_model(original_model)

    async def _run_prompt_request(
        self,
        user_text: str,
        collaboration_mode: CollaborationMode | None = None,
        allowed_tools: set[str] | None = None,
        model: str | None = None,
        as_subagent: bool = False,
        subagent_type: str | None = None,
        allow_writes: bool | None = None,
    ):
        try:
            await self._submit_prompt_message(
                user_text,
                collaboration_mode=collaboration_mode,
                allowed_tools=allowed_tools,
                model=model,
                as_subagent=as_subagent,
                subagent_type=subagent_type,
                allow_writes=allow_writes,
            )
        finally:
            self._is_running = False

    def _start_prompt_request(
        self,
        user_text: str,
        collaboration_mode: CollaborationMode | None = None,
        allowed_tools: set[str] | None = None,
        model: str | None = None,
        as_subagent: bool = False,
        subagent_type: str | None = None,
        allow_writes: bool | None = None,
    ):
        """Schedule a prompt request without blocking Textual event handling."""
        if self._is_running:
            return

        if not user_text.strip():
            return

        self._is_running = True
        task = asyncio.create_task(
            self._run_prompt_request(
                user_text,
                collaboration_mode=collaboration_mode,
                allowed_tools=allowed_tools,
                model=model,
                as_subagent=as_subagent,
                subagent_type=subagent_type,
                allow_writes=allow_writes,
            )
        )
        self._current_request_task = task
        task.add_done_callback(self._on_prompt_request_done)

    def _on_prompt_request_done(self, task: asyncio.Task):
        """Clear completed request task and consume exceptions from background work."""
        if self._current_request_task is task:
            self._current_request_task = None
        self.call_after_refresh(self._focus_input)
        self.call_after_refresh(self._refresh_sidebar)

        if task.cancelled():
            return

        try:
            task.exception()
        except asyncio.CancelledError:
            return

    async def on_user_input_message_submitted(self, event: UserInput.MessageSubmitted):
        """Handle user input submission with status bar."""
        self._start_prompt_request(event.text)

    def _replace_last_assistant_context_message(self, content: str):
        """Keep conversation context aligned with sanitized plan-mode output."""
        for message in reversed(self.agent.context.messages):
            if message.role == "assistant":
                message.content = content
                break

    def _schedule_stream_flush(self):
        """Coalesce high-frequency streaming chunks into fewer UI updates."""
        if self._stream_flush_scheduled:
            return
        self._stream_flush_scheduled = True
        try:
            self.set_timer(self.STREAM_FLUSH_INTERVAL, self._flush_streaming)
        except Exception:
            self._flush_streaming()

    def _flush_streaming(self):
        self._stream_flush_scheduled = False
        try:
            chat = self.query_one("#chat-panel", ChatWidget)
            streaming = chat.get_streaming_widget()
            if streaming is None:
                return
            streaming.flush_pending()
            chat.scroll_end(animate=False)
        except Exception:
            return

    def _normalize_plan_mode_response(self, content: str) -> str:
        """Prevent plan mode from rendering raw implementations in chat."""
        if self.collaboration_mode is not CollaborationMode.PLAN:
            return content
        if is_structured_plan_response(content):
            return content
        if self._current_request_todo_result:
            plan_markdown = todo_result_to_plan_markdown(self._current_request_todo_result)
            return f"```plan\n{plan_markdown}\n```"
        return get_plan_mode_decision_fallback()

    async def _render_command_action(self, action: CommandAction):
        """Render a structured command action in the TUI."""
        payload = action.payload or {}
        chat = self.query_one("#chat-panel", ChatWidget)

        if action.type == "append_message":
            chat.add_message(
                str(payload.get("role", "system")),
                str(payload.get("content", "")),
            )
            return

        if action.type == "open_model_picker":
            self.action_select_model()
            return

        if action.type == "open_endpoint_manager":
            self.action_manage_endpoints()
            return

        if action.type == "open_settings_screen":
            self.push_screen(
                SettingScreen(
                    self.settings,
                    app=self,
                )
            )
            return

        if action.type == "set_mode":
            mode_value = str(payload.get("mode", ""))
            try:
                mode = CollaborationMode(mode_value)
            except ValueError:
                return
            self.agent.set_collaboration_mode(mode)
            self.collaboration_mode = self.agent.collaboration_mode
            input_container = self.query_one("#input-container", InputContainer)
            input_container.set_collaboration_mode(self.collaboration_mode)
            self._refresh_sidebar()
            return

        if action.type == "start_agent_turn":
            prompt = str(payload.get("prompt", "")).strip()
            if not prompt:
                return
            mode_value = payload.get("mode")
            request_mode = None
            if mode_value:
                try:
                    request_mode = CollaborationMode(str(mode_value))
                except ValueError:
                    request_mode = self.collaboration_mode
                self.agent.set_collaboration_mode(request_mode)
                self.collaboration_mode = self.agent.collaboration_mode
                input_container = self.query_one("#input-container", InputContainer)
                input_container.set_collaboration_mode(self.collaboration_mode)
            allowed_tools_payload = payload.get("allowed_tools")
            allowed_tools = None
            if isinstance(allowed_tools_payload, list):
                allowed_tools = {str(tool) for tool in allowed_tools_payload}
            model = str(payload.get("model", "")).strip() or None
            allow_writes = (
                bool(payload.get("allow_writes"))
                if "allow_writes" in payload
                else None
            )
            self._start_prompt_request(
                prompt,
                collaboration_mode=request_mode,
                allowed_tools=allowed_tools,
                model=model,
                as_subagent=bool(payload.get("subagent")),
                subagent_type=str(payload.get("subagent_type", "")) or None,
                allow_writes=allow_writes,
            )
            return

        if action.type == "copy_to_clipboard":
            text = str(payload.get("text", ""))
            if not text:
                return
            try:
                self.set_clipboard(text)
            except Exception:
                pass
            return

    async def _render_command_result(self, command, input_name: str, result):
        """Render command output and side effects consistently."""
        chat = self.query_one("#chat-panel", ChatWidget)
        if command.name == "quit":
            return
        if result.message:
            chat.add_message("system", result.message)
        if result.require_input and result.prompt:
            chat.add_message("system", result.prompt)
        for action in result.actions or []:
            await self._render_command_action(action)
        if command.name in ("auth", "model", "endpoints") and not result.require_input:
            save_settings(self.settings)
        # Sync verification status bar after /verify runs the tool directly.
        if command.name == "verify":
            try:
                input_container = self.query_one("#input-container", InputContainer)
                status_bar = input_container.get_status_bar()
                status_bar.update_verification(
                    getattr(self.agent.verification_status, "last_status", "not_run")
                )
            except Exception:
                pass

    async def on_user_input_command_submitted(self, event: UserInput.CommandSubmitted):
        """Handle slash command submission without blocking event handling."""
        command_text = event.text.strip()
        if not command_text:
            return
        task = asyncio.create_task(self._run_command_submission(command_text))
        self._command_tasks.add(task)
        task.add_done_callback(self._on_command_submission_done)

    def _on_command_submission_done(self, task: asyncio.Task) -> None:
        self._command_tasks.discard(task)
        if task.cancelled():
            return
        try:
            task.exception()
        except asyncio.CancelledError:
            return

    async def _run_command_submission(self, command_text: str) -> None:
        """Execute a slash command and render its result."""
        chat = self.query_one("#chat-panel", ChatWidget)
        
        try:
            execution = await self.command_service.execute(command_text, self)
            result = execution.result
            command = execution.command
            if result is not None and command is None:
                if result.message:
                    chat.add_message("system", result.message)
                for action in result.actions or []:
                    await self._render_command_action(action)
                self._pending_command = None
                self._focus_input()
                return
            if result is not None and command is not None:
                await self._render_command_result(
                    command,
                    execution.input_name or command.name,
                    result,
                )
                if result.require_input:
                    self._pending_command = (command, command.name)
                else:
                    self._pending_command = None
            self._focus_input()
            
        except Exception as e:
            from codeflow import debug
            debug.log_error(e, f"Error executing command: {command_text}")
            try:
                chat.add_message("system", f"Command error: {str(e)}")
            except Exception:
                pass
            self._pending_command = None
            self._focus_input()
    
    async def on_user_input_shell_submitted(self, event: UserInput.ShellSubmitted):
        """Handle shell command submission"""
        chat = self.query_one("#chat-panel", ChatWidget)
        command = event.command
        
        if not command:
            return
        
        # Show the command in chat
        chat.add_message("user", f"!{command}")
        if self.session_manager.get_current_session() is None:
            self.session_manager.create_session(model=self.model_client.current_model or "", cwd=str(Path.cwd()))
        self.session_manager.add_message("user", f"!{command}", kind="shell")
        self.session_manager.save_session()
        self._start_shell_command(command)
        self._focus_input()

    def _start_shell_command(self, command: str) -> None:
        """Run a shell command without blocking Textual event handling."""
        task = asyncio.create_task(self._run_shell_command(command))
        self._shell_command_tasks.add(task)
        task.add_done_callback(self._on_shell_command_done)

    def _on_shell_command_done(self, task: asyncio.Task) -> None:
        self._shell_command_tasks.discard(task)
        if task.cancelled():
            return
        try:
            task.exception()
        except asyncio.CancelledError:
            return

    async def _run_shell_command(self, command: str) -> None:
        """Execute a shell command and render its result."""
        try:
            chat = self.query_one("#chat-panel", ChatWidget)
        except Exception:
            return

        try:
            shell_tool = self.tools.get("Bash")
            if shell_tool:
                result = await shell_tool.execute(command)
                chat.add_message("system", f"$ {command}\n{result}")
                self.session_manager.add_message("system", f"$ {command}\n{result}", kind="shell")
                self.session_manager.save_session()
            else:
                chat.add_message("system", "Error: Shell tool not available")
                self.session_manager.add_message("system", "Error: Shell tool not available", kind="shell")
                self.session_manager.save_session()
            self._focus_input()
        except Exception as e:
            from codeflow import debug
            debug.log_error(e, f"Error executing shell command: {command}")
            chat.add_message("system", f"Error executing command: {str(e)}")
            self.session_manager.add_message("system", f"Error executing command: {str(e)}", kind="shell")
            self.session_manager.save_session()
            self._focus_input()
    
    def on_user_input_completion_requested(self, event: UserInput.CompletionRequested):
        """Handle completion request"""
        completer = self.query_one("#command-completer", CommandCompleter)
        text = event.text
        prefix = text[1:] if text.startswith("/") else text

        if " " not in prefix:
            completer.show(prefix)
        else:
            items, filter_text = self._get_argument_completion_items(prefix, event.cursor_position)
            if items:
                completer.show_arguments(items, filter_text=filter_text)
            else:
                completer.hide()

    def _get_argument_completion_items(
        self,
        text: str,
        cursor_position: int,
    ) -> tuple[list[CompletionItem], str]:
        before_cursor = text[:cursor_position]
        if not before_cursor.strip():
            return [], ""

        parts = before_cursor.split()
        if before_cursor.endswith(" "):
            parts.append("")
        if not parts:
            return [], ""

        command_name = parts[0].lstrip("/")
        canonical_name = self.command_registry.resolve_name(command_name) or command_name
        args = parts[1:]
        filter_text = args[-1] if args else ""

        items: list[CompletionItem] = []

        if canonical_name == "model":
            model_ids = {
                value
                for value in (
                    self.model_client.current_model,
                    getattr(self.settings.model, "current_model", ""),
                )
                if value
            }
            endpoints = []
            enabled_endpoints = getattr(getattr(self.settings, "model", None), "enabled_endpoints", None)
            if callable(enabled_endpoints):
                endpoints = enabled_endpoints()
            elif isinstance(getattr(getattr(self.settings, "model", None), "endpoints", None), list):
                endpoints = [
                    endpoint
                    for endpoint in self.settings.model.endpoints
                    if getattr(endpoint, "enabled", False)
                ]
            prefix_models = (
                len(endpoints) > 1
                or any(getattr(endpoint, "id", "default") != "default" for endpoint in endpoints)
            )
            model_reference = getattr(getattr(self.settings, "model", None), "model_reference", None)
            for endpoint in endpoints:
                default_model = getattr(endpoint, "default_model", "")
                if not default_model:
                    continue
                if prefix_models and callable(model_reference):
                    model_ids.add(model_reference(endpoint.id, default_model))
                elif prefix_models:
                    model_ids.add(f"{endpoint.id}/{default_model}")
                else:
                    model_ids.add(default_model)
            items.extend(
                CompletionItem(
                    value=model_id,
                    label=model_id,
                    description="configured model",
                    category="Model",
                )
                for model_id in sorted(model_ids)
            )
        elif canonical_name in {"skill"}:
            items.extend(self._skill_completion_items())
        elif canonical_name in {"agent"}:
            items.extend(self._agent_completion_items())
        elif canonical_name in {"resume"}:
            items.extend(self._session_completion_items())
        elif canonical_name == "chat":
            if len(args) <= 1:
                items.extend(
                    CompletionItem(value=value, label=value, description="chat subcommand", category="Session")
                    for value in ("save", "list", "resume", "delete")
                )
            elif args[0] in {"resume", "delete"} and len(args) == 2:
                items.extend(self._session_completion_items())
        elif canonical_name == "monitor":
            if len(args) <= 1:
                items.extend(
                    CompletionItem(value=value, label=value, description="monitor action", category="Debug")
                    for value in ("list", "read", "stop")
                )
            elif args[0] in {"read", "stop"} and len(args) == 2:
                items.extend(self._background_task_completion_items())
        elif command_name == "stop" or canonical_name == "stop":
            items.extend(self._background_task_completion_items())

        if canonical_name in {"diff", "format", "revert", "review", "eval", "mention"}:
            items.extend(self._path_completion_items(filter_text))

        return items, filter_text

    def _skill_completion_items(self) -> list[CompletionItem]:
        try:
            skills = self.agent.list_skills()
        except Exception:
            skills = []
        return [
            CompletionItem(
                value=skill,
                label=skill,
                description="loaded skill",
                category="Skills",
                source="skill",
            )
            for skill in sorted(skills)
        ]

    def _agent_completion_items(self) -> list[CompletionItem]:
        try:
            subagent_system = getattr(self.agent, "subagent_system", None)
            if subagent_system is None:
                return []
            names = subagent_system.role_loader.list_names()
        except Exception:
            return []
        result = []
        for name in sorted(names):
            role = subagent_system.role_loader.resolve(name, model_client=None)
            nick = f" ({role.nickname})" if role.nickname else ""
            desc = role.description[:60] if role.description else "subagent"
            result.append(
                CompletionItem(
                    value=name,
                    label=name + nick,
                    description=desc,
                    category="Agent",
                    source="agent",
                )
            )
        return result

    def _session_completion_items(self) -> list[CompletionItem]:
        now = time.monotonic()
        if self._session_completion_cache is not None:
            cached_at, cached_items = self._session_completion_cache
            if now - cached_at < self.SESSION_COMPLETION_CACHE_TTL:
                return list(cached_items)

        sessions = self.session_manager.list_sessions()
        items = []
        for session in sessions:
            session_id = session["id"] if isinstance(session, dict) else session.id
            title = session.get("title", "") if isinstance(session, dict) else getattr(session, "title", "")
            items.append(
                CompletionItem(
                    value=session_id,
                    label=session_id,
                    description=title or "saved session",
                    category="Session",
                )
            )
        self._session_completion_cache = (now, list(items))
        return items

    def _background_task_completion_items(self) -> list[CompletionItem]:
        tool = self.tools.get("Monitor")
        manager = getattr(tool, "_bg_manager", None)
        tasks = getattr(manager, "_tasks", {}) if manager is not None else {}
        return [
            CompletionItem(
                value=task_id,
                label=task_id,
                description=getattr(task, "command", "background task"),
                category="Debug",
            )
            for task_id, task in sorted(tasks.items())
        ]

    def _path_completion_items(self, filter_text: str) -> list[CompletionItem]:
        token = filter_text.strip()
        base = Path.cwd()
        if token:
            candidate = Path(token).expanduser()
            directory = candidate.parent if str(candidate.parent) != "." else Path(".")
            prefix = candidate.name
        else:
            directory = Path(".")
            prefix = ""

        if directory.is_absolute():
            search_dir = directory
            display_prefix = str(directory)
        else:
            search_dir = (base / directory).resolve(strict=False)
            display_prefix = "" if str(directory) == "." else f"{directory}/"

        try:
            entries = sorted(search_dir.iterdir(), key=lambda path: (not path.is_dir(), path.name.lower()))
        except OSError:
            return []

        items = []
        for entry in entries[:80]:
            if prefix and not entry.name.startswith(prefix):
                continue
            label = f"{display_prefix}{entry.name}"
            value = label + ("/" if entry.is_dir() else "")
            items.append(
                CompletionItem(
                    value=value,
                    label=value,
                    description="directory" if entry.is_dir() else "file",
                    category="Path",
                )
            )
        return items
    
    def on_user_input_completion_navigate(self, event: UserInput.CompletionNavigate):
        """Handle completion navigation"""
        completer = self.query_one("#command-completer", CommandCompleter)
        if completer.is_visible():
            if event.direction == "up":
                completer.select_prev()
            else:
                completer.select_next()
    
    def on_user_input_completion_select(self, event: UserInput.CompletionSelect):
        """Handle completion selection"""
        completer = self.query_one("#command-completer", CommandCompleter)
        input_widget = self.query_one(UserInput)
        
        if completer.is_visible():
            selected = completer.get_selected()
            if selected:
                if completer.get_selected_kind() == "argument":
                    input_widget.apply_argument_completion(selected)
                else:
                    input_widget.apply_completion(selected)
                completer.hide()
    
    def on_user_input_completion_cancel(self, event: UserInput.CompletionCancel):
        """Handle completion cancel"""
        completer = self.query_one("#command-completer", CommandCompleter)
        completer.hide()

    async def on_decision_selector_widget_submitted(self, event: DecisionSelectorWidget.Submitted):
        """Handle a plan-mode decision chosen from the selector widget."""
        chat = self.query_one("#chat-panel", ChatWidget)
        chat.dismiss_decision_prompt()
        if self._pending_user_question_future is not None:
            if not self._pending_user_question_future.done():
                self._pending_user_question_future.set_result(event.answer)
            self._focus_input()
            return
        self._start_prompt_request(event.answer)

    async def _cleanup(self):
        tasks = [
            *(task for task in self._command_tasks if not task.done()),
            *(task for task in self._shell_command_tasks if not task.done()),
        ]
        if self._current_request_task is not None and not self._current_request_task.done():
            tasks.append(self._current_request_task)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._command_tasks.clear()
        self._shell_command_tasks.clear()
        bg_tool = self.tools.get("Monitor")
        if bg_tool is not None and hasattr(bg_tool, "_bg_manager"):
            await bg_tool._bg_manager.cleanup()
        await self.model_client.close()

    async def on_unmount(self):
        await self._cleanup()
        # Persist input history to disk on exit
        if self._history_store is not None:
            self._history_store.flush_all()

    def exit(self, result=None):
        """Exit the application with summary report"""
        if self.PRINT_EXIT_REPORT:
            stats = get_stats()
            stats.finish()
            report = stats.format_report()
            print(report, flush=True)

        super().exit(result)

    def action_quit(self):
        """Handle quit action (Q key or Ctrl+Q)"""
        self.exit()
