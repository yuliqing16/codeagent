"""Main TUI application"""

import asyncio
from pathlib import Path
from textual.app import App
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
from codeflow.config import load_settings
from codeflow.config.settings import save_settings
from codeflow.model.client import OpenAIClient
from codeflow.agent.core import Agent
from codeflow.agent.context import ContextManager, Message
from codeflow.agent.history import SessionManager
from codeflow.tools.registry import ToolRegistry
from codeflow.tools.file_ops import ReadTool, WriteTool, LSTool
from codeflow.tools.shell import BashTool
from codeflow.tools.search import GlobTool, GrepTool
from codeflow.tools.web import WebFetchTool, WebSearchTool
from codeflow.tools.todo import TodoWriteTool
from codeflow.tui.widgets.chat import ChatWidget, DecisionSelectorWidget
from codeflow.tui.widgets.input import UserInput, CommandCompleter, InputContainer, InputMode
from codeflow.tui.widgets.preview import PreviewWidget
from codeflow.tui.widgets.progress import ProgressPanel
from codeflow.tui.widgets.tool_call import ToolCallWidget
from codeflow.tui.screens.model_select import ModelSelectScreen
from codeflow.skills.loader import SkillLoader
from codeflow.commands.registry import CommandRegistry
from codeflow.commands.base import CommandContext
from codeflow.commands.builtin import (
    HelpCommand, ClearCommand, AboutCommand,
    ToolsCommand, SkillsCommand, SkillCommand, QuitCommand,
    ModelCommand, AuthCommand, ChatCommand,
    ExportCommand, CompressCommand, InitCommand, StatsCommand
)
from codeflow import debug as debug_module
from codeflow.stats import get_stats


class CodeFlowApp(App):
    """CodeFlow TUI Application"""
    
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
        width: 36;
        min-width: 28;
        max-width: 42;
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
        margin-top: 1;
        margin-bottom: 1;
    }
    
    MarkdownH2 {
        text-style: bold;
        color: #f2f5f9;
        margin-top: 1;
        margin-bottom: 1;
    }
    
    MarkdownH3 {
        text-style: bold;
        margin-top: 1;
        margin-bottom: 1;
    }
    
    MarkdownParagraph {
        margin-bottom: 1;
    }
    
    MarkdownFence {
        background: #0f1723;
        margin: 1 0;
        padding: 1;
    }
    
    MarkdownBlockQuote {
        background: #0f1723;
        border-left: thick #375a7f;
        margin: 1 0;
        padding: 1;
    }
    
    MarkdownBulletList, MarkdownOrderedList {
        margin-left: 2;
    }
    
    MarkdownTable {
        margin: 1;
    }
    """
    
    BINDINGS = [
        Binding("m", "select_model", "Model"),
        Binding("s", "manage_skills", "Skills"),
        Binding("c", "clear_context", "Clear"),
        Binding("q", "quit", "Quit"),
        Binding("escape", "cancel_operation", "Cancel"),
        Binding("ctrl+c", "cancel_operation", show=False, priority=True),
        Binding("shift+tab", "cycle_collaboration_mode", show=False, priority=True),
        Binding("backtab", "cycle_collaboration_mode", show=False, priority=True),
    ]
    
    NARROW_SCREEN_THRESHOLD = 80
    
    def __init__(self, debug: bool = False):
        super().__init__()
        self._debug_mode = debug
        self._narrow_mode = False
        self.collaboration_mode = CollaborationMode.BUILD
        self.settings = load_settings()
        self.session_manager = SessionManager()
        self._tool_call_widgets: dict[str, ToolCallWidget] = {}
        self._init_model_client()
        self._init_tools()
        self._init_agent()
        self._init_commands()
        self._stream_buffer = ""
        self._thinking_buffer = ""
        self._full_response = ""
        self._current_request_todo_result: str | None = None
        self._thinking_started = False
        self._streaming_started = False
        self._is_running = False
    
    def _init_model_client(self):
        """Initialize model client"""
        self.model_client = OpenAIClient(
            base_url=self.settings.model.base_url,
            api_key=self.settings.model.api_key
        )
        self.model_client.current_model = self.settings.model.current_model
    
    def _init_tools(self):
        """Initialize tool registry"""
        self.tools = ToolRegistry()
        
        # File operations
        self.tools.register(ReadTool())
        self.tools.register(WriteTool())
        self.tools.register(LSTool())
        
        # Shell execution
        self.tools.register(BashTool(
            timeout=self.settings.tools.shell.timeout,
            blocked_commands=self.settings.tools.shell.blocked_commands
        ))
        
        # Search tools
        self.tools.register(GlobTool())
        self.tools.register(GrepTool())
        
        # Web tools
        self.tools.register(WebFetchTool())
        self.tools.register(WebSearchTool())
        
        # Task management
        self.tools.register(TodoWriteTool())
    
    def _init_agent(self):
        """Initialize agent"""
        self.agent = Agent(
            model_client=self.model_client,
            context=ContextManager(max_tokens=self.settings.get_max_context_tokens()),
            tools=self.tools,
            skills=SkillLoader(),
            on_stream=self._on_stream,
            on_tool_start=self._on_tool_start,
            on_tool_end=self._on_tool_end,
            on_subagent=self._on_subagent,
        )
        self._load_project_context()
    
    def _load_project_context(self):
        """Load project-level context files like AGENTS.md (permanent, survives clear)"""
        import os
        cwd = os.getcwd()
        
        agents_path = os.path.join(cwd, "AGENTS.md")
        if os.path.exists(agents_path):
            try:
                content = open(agents_path).read()
                self.agent.context.add_project_doc("AGENTS.md", content)
            except Exception:
                pass

    def set_current_model(self, model_id: str):
        """Synchronize selected model across settings, client, and context budget."""
        self.model_client.current_model = model_id
        self.settings.model.current_model = model_id
        self.agent.context.max_tokens = self.settings.get_max_context_tokens()

        session = self.session_manager.get_current_session()
        if session is not None:
            session.model = model_id

        if self.is_running:
            input_container = self.query_one("#input-container", InputContainer)
            status_bar = input_container.get_status_bar()
            status_bar.update_context(
                self.agent.context.count_rendered_tokens(),
                self.settings.get_max_context_tokens(),
            )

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

        if session.model:
            self.set_current_model(session.model)

        input_container = self.query_one("#input-container", InputContainer)
        status_bar = input_container.get_status_bar()
        status_bar.update_context(
            self.agent.context.count_rendered_tokens(),
            self.settings.get_max_context_tokens(),
        )
        return True

    def _sync_file_context_from_tool(self, name: str, args: dict, is_error: bool):
        if is_error:
            return

        file_path = args.get("file_path")
        if not file_path:
            return

        path = Path(file_path)
        if name == "Read":
            if not path.exists():
                return
            content = path.read_text()
        elif name == "Write":
            content = args.get("content", "")
        else:
            return

        last_modified = path.stat().st_mtime if path.exists() else 0.0
        self.agent.context.add_file(str(path), content, last_modified)
        if not self.session_manager.get_current_session():
            self.session_manager.create_session(model=self.model_client.current_model)
        self.session_manager.add_file(str(path), content, last_modified)
        self.show_file_preview(str(path), content)
    
    def _init_commands(self):
        """Initialize command registry"""
        self.command_registry = CommandRegistry()
        self.command_registry.register(HelpCommand())
        self.command_registry.register(ClearCommand())
        self.command_registry.register(AboutCommand())
        self.command_registry.register(ToolsCommand())
        self.command_registry.register(SkillsCommand())
        self.command_registry.register(SkillCommand())
        self.command_registry.register(QuitCommand())
        self.command_registry.register(ModelCommand())
        self.command_registry.register(AuthCommand())
        self.command_registry.register(ChatCommand())
        self.command_registry.register(ExportCommand())
        self.command_registry.register(CompressCommand())
        self.command_registry.register(InitCommand())
        self.command_registry.register(StatsCommand())
    
    def _on_subagent(self, task_id: str, status: str):
        """Handle subagent progress"""
        self.notify(f"SubAgent [{task_id}]: {status}")
    
    def compose(self):
        yield Header()
        with Container(id="main-container"):
            yield ChatWidget(id="chat-panel", classes="main-stage")
            yield ProgressPanel(id="progress-panel", classes="activity-panel-hidden")
            yield PreviewWidget(id="preview-panel", classes="side-panel preview-sidebar")
        yield InputContainer(self.command_registry, id="input-container")
    
    def on_mount(self):
        """Initialize layout based on screen size"""
        self._update_layout_for_screen_size()
        
        # Initialize status bar context display
        input_container = self.query_one("#input-container", InputContainer)
        input_container.set_collaboration_mode(self.collaboration_mode)
        status_bar = input_container.get_status_bar()
        current_tokens = self.agent.context.count_rendered_tokens()
        status_bar.update_context(current_tokens, self.settings.get_max_context_tokens())
    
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
        preview_panel = self.query_one("#preview-panel", PreviewWidget)
        
        if narrow_mode:
            main_container.add_class("narrow-mode")
            preview_panel.add_class("side-panel-hidden")
        else:
            main_container.remove_class("narrow-mode")
            preview_panel.remove_class("side-panel-hidden")
    
    def _on_stream(self, content: str):
        """Handle streaming content from agent"""
        self._stream_buffer += content
        self._full_response += content
    
    def _on_tool_start(self, name: str, args: dict, call_id: str):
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
        status_bar.update_operation(f"调用工具: {name}")
        
        # Add to ProgressPanel
        progress_panel = self.query_one("#progress-panel", ProgressPanel)
        progress_panel.add_running(call_id, name)
    
    def _on_tool_end(self, name: str, result: str, elapsed_ms: float, call_id: str):
        """Handle tool call end"""
        is_error = result.startswith("Error:")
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

        self._sync_file_context_from_tool(name, args, is_error)
        if name == "TodoWrite" and not is_error:
            self._current_request_todo_result = result

        # Update context token count
        input_container = self.query_one("#input-container", InputContainer)
        status_bar = input_container.get_status_bar()
        status_bar.update_context(
            self.agent.context.count_rendered_tokens(
                pending_messages=[Message(role="tool", content=result, tool_call_id=call_id)]
            ),
            self.settings.get_max_context_tokens(),
        )

        # Record tool call stats
        stats = get_stats()
        stats.record_tool_call(name, call_id, elapsed_ms, is_error=is_error)
    
    def action_select_model(self):
        """Open model selection dialog"""
        self.push_screen(ModelSelectScreen(self.model_client, on_selected=self.set_current_model))
    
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
        self.collaboration_mode = self.collaboration_mode.next_mode()
        input_container = self.query_one("#input-container", InputContainer)
        input_container.set_collaboration_mode(self.collaboration_mode)
    
    def action_cancel_operation(self):
        """Cancel the currently running operation"""
        if not self._is_running:
            return
        
        self.agent.cancel()
        
        # Update status bar
        try:
            input_container = self.query_one("#input-container", InputContainer)
            status_bar = input_container.get_status_bar()
            status_bar.update_status("cancelled")
            status_bar.update_operation("已中断")
            status_bar.stop()
        except Exception:
            pass
        
        # Show cancellation message in chat
        chat = self.query_one("#chat-panel", ChatWidget)
        chat.add_message("system", "\n⚠️ 操作已中断")
    
    def action_clear_context(self):
        """Clear conversation context and start new session"""
        chat = self.query_one("#chat-panel", ChatWidget)
        chat.clear()
        self.agent.context.clear()
        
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
        self.session_manager.create_session(model=self.model_client.current_model)
        
        self.notify("Context cleared, new session started")
    
    def show_file_preview(self, path: str, content: str):
        """Display a file in the preview panel"""
        preview = self.query_one("#preview-panel", PreviewWidget)
        preview.show_file(path, content)
    
    async def _submit_prompt_message(self, user_text: str):
        """Handle a prompt-style message submission."""
        chat = self.query_one("#chat-panel", ChatWidget)
        input_container = self.query_one("#input-container", InputContainer)
        status_bar = input_container.get_status_bar()
        user_text = user_text.strip()
        
        if not user_text:
            return
        
        # Ensure session exists
        if not self.session_manager.get_current_session():
            self.session_manager.create_session(model=self.model_client.current_model)
        
        chat.add_message("user", user_text)
        self.session_manager.add_message("user", user_text)
        
        if not self.model_client.api_key:
            chat.add_message("system", "Error: No API key configured. Set OPENAI_API_KEY environment variable.")
            return
        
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

        # Start API call timing
        stats = get_stats()
        stats.start_api_call()
        extra_system_prompts = get_mode_system_prompts(self.collaboration_mode)
        input_tokens = self.agent.context.count_rendered_tokens(
            pending_messages=[Message(role="user", content=user_text)],
            extra_system_prompts=extra_system_prompts,
        )
        
        # Update context usage to reflect what is being sent
        status_bar.update_context(input_tokens, self.settings.get_max_context_tokens())

        try:
            # Mark as running
            self._is_running = True
            
            # Start thinking state
            status_bar.start("thinking", "思考中...")

            async for chunk in self.agent.process(
                user_text,
                collaboration_mode=self.collaboration_mode,
            ):
                # Handle reasoning/thinking content
                if chunk.reasoning_content:
                    if not self._thinking_started:
                        self._thinking_started = True
                    self._thinking_buffer += chunk.reasoning_content
                    if self.collaboration_mode is not CollaborationMode.PLAN:
                        streaming = chat.ensure_streaming()
                        streaming.append_thinking(chunk.reasoning_content)
                        chat.scroll_end(animate=False)
                
                # Handle main content
                if chunk.content:
                    response_content_buffer += chunk.content
                    if not self._streaming_started:
                        self._streaming_started = True
                        status_bar.update_status("streaming")
                        status_bar.update_operation("回复中...")
                    if self.collaboration_mode is not CollaborationMode.PLAN:
                        streaming = chat.ensure_streaming()
                        streaming.append_content(chunk.content)
                        chat.scroll_end(animate=False)
            
            # Finalize
            if self.collaboration_mode is not CollaborationMode.PLAN:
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

            # Record API call stats
            output_tokens = len(self._full_response.split()) if self._full_response else 0
            stats.end_api_call(
                model_name=self.model_client.current_model or "unknown",
                input_tokens=input_tokens,
                output_tokens=output_tokens
            )

            # Save to session
            if self._full_response:
                self.session_manager.add_message("assistant", self._full_response)
                self.session_manager.save_session()

        except Exception as e:
            from codeflow import debug
            debug.log_error(e, "Error in user input message processing")
            status_bar.stop()
            chat.finish_streaming()
            # Still record the API call even if it failed
            stats.end_api_call(
                model_name=self.model_client.current_model or "unknown",
                input_tokens=input_tokens,
                output_tokens=0
            )
            chat.add_message("system", f"Error: {str(e)}")
        finally:
            self._is_running = False

    async def on_user_input_message_submitted(self, event: UserInput.MessageSubmitted):
        """Handle user input submission with status bar."""
        await self._submit_prompt_message(event.text)

    def _replace_last_assistant_context_message(self, content: str):
        """Keep conversation context aligned with sanitized plan-mode output."""
        for message in reversed(self.agent.context.messages):
            if message.role == "assistant":
                message.content = content
                break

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
    
    async def on_user_input_command_submitted(self, event: UserInput.CommandSubmitted):
        """Handle slash command submission"""
        chat = self.query_one("#chat-panel", ChatWidget)
        command_text = event.text.strip()
        if command_text and not command_text.startswith("/"):
            command_text = f"/{command_text}"
        
        # Parse command
        name, args = self.command_registry.parse(command_text)
        
        if name is None:
            # Just "/" entered - show all commands
            lines = ["Available commands:"]
            lines.append(self.command_registry.format_command_list())
            chat.add_message("system", "\n".join(lines))
            return
        
        command = self.command_registry.get(name)
        if command is None:
            # Try fuzzy match
            matches = self.command_registry.fuzzy_match(name)
            if matches:
                if len(matches) == 1:
                    # Single match - use it
                    command = matches[0]
                    chat.add_message("system", f"Command '/{name}' not found, using '/{command.name}'")
                else:
                    # Multiple matches - show suggestions
                    lines = [f"Unknown command: /{name}", "", "Did you mean:"]
                    lines.append(self.command_registry.format_command_list(matches))
                    chat.add_message("system", "\n".join(lines))
                    return
            else:
                # No match at all
                lines = [f"Unknown command: /{name}", "", "Available commands:"]
                lines.append(self.command_registry.format_command_list())
                chat.add_message("system", "\n".join(lines))
                return
        
        # Execute command
        ctx = CommandContext(app=self, args=args, raw_input=command_text)
        
        try:
            result = await command.execute(ctx)
            
            if result.message:
                chat.add_message("system", result.message)
            
            # Save settings if modified
            if command.name in ("auth", "model"):
                save_settings(self.settings)
            
        except Exception as e:
            from codeflow import debug
            debug.log_error(e, f"Error executing command: {command_text}")
            chat.add_message("system", f"Command error: {str(e)}")
    
    async def on_user_input_shell_submitted(self, event: UserInput.ShellSubmitted):
        """Handle shell command submission"""
        chat = self.query_one("#chat-panel", ChatWidget)
        command = event.command
        
        if not command:
            return
        
        # Show the command in chat
        chat.add_message("user", f"!{command}")
        
        # Execute the shell command
        try:
            shell_tool = self.tools.get("Bash")
            if shell_tool:
                result = await shell_tool.execute(command)
                chat.add_message("system", f"$ {command}\n{result}")
            else:
                chat.add_message("system", "Error: Shell tool not available")
        except Exception as e:
            from codeflow import debug
            debug.log_error(e, f"Error executing shell command: {command}")
            chat.add_message("system", f"Error executing command: {str(e)}")
    
    def on_user_input_completion_requested(self, event: UserInput.CompletionRequested):
        """Handle completion request"""
        completer = self.query_one("#command-completer", CommandCompleter)
        text = event.text
        prefix = text[1:] if text.startswith("/") else text

        if " " not in prefix:
            completer.show(prefix)
        else:
            completer.hide()
    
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
        await self._submit_prompt_message(event.answer)

    def exit(self, result=None):
        """Exit the application with summary report"""
        # Get stats and prepare report
        stats = get_stats()
        stats.finish()
        report = stats.format_report()

        # Print report BEFORE calling parent exit (while terminal is still in normal mode)
        print(report, flush=True)

        # Call parent exit
        super().exit(result)

    def action_quit(self):
        """Handle quit action (Q key or Ctrl+Q)"""
        self.exit()
