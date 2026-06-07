//! Main TUI application — event loop, layout, streaming agent execution.
//!
//! This is the core file that ties together all TUI components and
//! provides an experience aligned with the Python codeflow TUI.
//!
//! Layout (matching Python CodeFlow):
//! ┌──────────────────────────────────┬──────────────┐
//! │                                  │   Agent      │
//! │   Chat Area                      │ Overview │ .. │
//! │   (scrollable, tool groups       │              │
//! │    expandable on click)          │  content     │
//! │                                  │              │
//! ├──────────────────────────────────┤              │
//! │ > input area                     │              │
//! ├──────────────────────────────────┤              │
//! │ Context: 0% [░░░░░░░░░░] Verify │              │
//! ├──────────────────────────────────┤              │
//! │ Build · Prompt · Shift+Tab mode │              │
//! └──────────────────────────────────┴──────────────┘

use std::io;
use std::path::PathBuf;
use std::time::{Duration, Instant};

use anyhow::Result;
use crossterm::{
    event::{self, DisableMouseCapture, EnableMouseCapture, Event, KeyCode, KeyEvent, KeyModifiers, MouseEvent, MouseEventKind},
    execute,
    terminal::{EnterAlternateScreen, LeaveAlternateScreen, disable_raw_mode, enable_raw_mode},
};
use ratatui::{
    Frame, Terminal,
    backend::CrosstermBackend,
    layout::{Constraint, Direction, Layout, Position, Rect},
    style::{Color, Modifier, Style},
    text::{Line, Span},
    widgets::{Block, Borders, Clear, Paragraph, Wrap},
};
use tokio::sync::mpsc;

use crate::agent::collaboration::CollaborationMode;
use crate::agent::ModelResponder;
use crate::config::Settings;
use crate::runtime::build_runtime_with_continue;
use crate::stats::StatsTracker;

use super::chat::{ChatState, ToolCallEntry, ToolCallStatus};
use super::completion::CompletionState;
use super::input::{InputMode, InputState, SubmittedInput};
use super::sidebar::SidebarState;
use super::status_bar::{ProgressStatus, StatusBarState};

// ── Agent-to-UI messages (via tokio channel) ────────────────────────

/// Messages sent from the background agent task to the UI.
#[derive(Debug)]
enum AgentMsg {
    /// Streaming content chunk.
    StreamContent { content: String },
    /// Thinking/reasoning content chunk.
    ThinkingContent { content: String },
    /// A tool call started.
    ToolStart {
        call_id: String,
        name: String,
        target: String,
    },
    /// A tool call completed.
    ToolEnd {
        #[allow(dead_code)]
        call_id: String,
        name: String,
        result: String,
        elapsed_ms: f64,
        is_error: bool,
    },
    /// Agent processing completed.
    Done { content: String },
    /// Agent processing failed.
    Error { message: String },
    /// TodoWrite result for plan card.
    TodoResult { content: String },
    /// Token usage update from API response.
    TokenUsage { input_tokens: u64, output_tokens: u64, cached_tokens: u64 },
    /// Context token estimate update.
    ContextTokens { current: u64, max: u64 },
}

// ── Application state ───────────────────────────────────────────────

/// Main application state for the TUI.
struct App {
    chat: ChatState,
    input: InputState,
    sidebar: SidebarState,
    status: StatusBarState,
    completion: CompletionState,
    running: bool,
    is_processing: bool,
    narrow_mode: bool,
    workspace_root: PathBuf,
    stats: StatsTracker,
    model_name: String,
    /// Channel to receive agent messages.
    agent_rx: Option<mpsc::Receiver<AgentMsg>>,
    /// Cached layout regions for mouse hit-testing.
    chat_rect: Rect,
    input_rect: Rect,
    status_rect: Rect,
    sidebar_rect: Rect,
    /// Last agent task start time, for elapsed time display.
    task_start: Option<Instant>,
}

impl App {
    fn new(workspace_root: PathBuf) -> Self {
        Self {
            chat: ChatState::new(),
            input: InputState::new(),
            sidebar: SidebarState::new(),
            status: StatusBarState::new(),
            completion: CompletionState::new(),
            running: true,
            is_processing: false,
            narrow_mode: false,
            workspace_root,
            stats: StatsTracker::new(),
            model_name: String::new(),
            agent_rx: None,
            chat_rect: Rect::default(),
            input_rect: Rect::default(),
            status_rect: Rect::default(),
            sidebar_rect: Rect::default(),
            task_start: None,
        }
    }

    fn toggle_collaboration_mode(&mut self) {
        let new_mode = match self.status.mode() {
            "Build" => CollaborationMode::Plan,
            _ => CollaborationMode::Build,
        };
        crate::tools::plan_mode::set_shared_mode(new_mode);
        self.status.set_mode(&new_mode.to_string());
    }

    /// Cancel the currently running agent task.
    fn cancel_agent(&mut self) {
        if self.is_processing {
            self.chat.finish_streaming();
            self.chat.add_message("system", "\nOperation cancelled");
            self.status.start_progress(ProgressStatus::Cancelled, "Cancelled");
            self.is_processing = false;
            self.agent_rx = None;
            self.task_start = None;
        }
    }

    /// Process pending agent messages from the channel.
    fn process_agent_messages(&mut self) {
        // Take the receiver out temporarily to avoid borrow conflicts
        let Some(mut rx) = self.agent_rx.take() else {
            return;
        };
        let mut done = false;
        while let Ok(msg) = rx.try_recv() {
            match msg {
                AgentMsg::StreamContent { content } => {
                    self.chat.append_streaming(&content);
                    if self.status.progress_status() != ProgressStatus::Streaming {
                        self.status.start_progress(ProgressStatus::Streaming, "Responding...");
                    }
                }
                AgentMsg::ThinkingContent { content } => {
                    self.chat.append_thinking(&content);
                }
                AgentMsg::ToolStart { call_id, name, target } => {
                    // Finalize streaming before adding tool call
                    self.chat.finish_streaming();
                    self.status.start_progress(ProgressStatus::ToolCall, &format!("Tool: {name}"));

                    // Add tool call entry to the last group (or create a new one)
                    let entry = ToolCallEntry {
                        call_id,
                        name,
                        target,
                        status: ToolCallStatus::Running,
                        elapsed_ms: 0.0,
                        result_preview: String::new(),
                        expanded: false,
                    };
                    self.chat.add_tool_call_entry(entry);
                    self.stats.record_tool_call();
                }
                AgentMsg::ToolEnd { call_id: _, name, result, elapsed_ms, is_error } => {
                    // Update the last tool call in the last group
                    self.chat.update_last_tool_call(&name, is_error, elapsed_ms, &result);

                    // Update status — if more tools might come, stay in ToolCall; otherwise Thinking
                    self.status.start_progress(ProgressStatus::Thinking, "Thinking...");

                    if name == "TodoWrite" && !is_error {
                        self.chat.add_plan_card("Updated Plan", &result);
                    }
                }
                AgentMsg::Done { content: _ } => {
                    self.chat.finish_streaming();
                    self.status.stop_progress();
                    self.is_processing = false;
                    self.task_start = None;
                    done = true;
                }
                AgentMsg::Error { message } => {
                    self.chat.finish_streaming();
                    self.chat.add_message("system", &format!("⚠ Error: {message}"));
                    self.status.stop_progress();
                    self.is_processing = false;
                    self.task_start = None;
                    done = true;
                }
                AgentMsg::TodoResult { content } => {
                    self.chat.add_plan_card("Updated Plan", &content);
                }
                AgentMsg::TokenUsage { input_tokens, output_tokens, cached_tokens } => {
                    self.stats.record_api_request(input_tokens, output_tokens, cached_tokens);
                }
                AgentMsg::ContextTokens { current, max } => {
                    self.status.set_context(current, max);
                }
            }
        }
        // Put the receiver back only if not done
        if !done {
            self.agent_rx = Some(rx);
        }
    }
}

// ── Layout and drawing ──────────────────────────────────────────────

const NARROW_SCREEN_THRESHOLD: u16 = 80;
const SIDEBAR_WIDTH: u16 = 36;

fn draw(f: &mut Frame, app: &mut App) {
    let size = f.area();
    let show_sidebar = size.width > NARROW_SCREEN_THRESHOLD && !app.narrow_mode;

    // ── Main horizontal split: left (chat + input) | right (sidebar) ──
    let main_chunks = if show_sidebar {
        Layout::default()
            .direction(Direction::Horizontal)
            .constraints([Constraint::Min(50), Constraint::Length(SIDEBAR_WIDTH)])
            .split(size)
    } else {
        Layout::default()
            .direction(Direction::Horizontal)
            .constraints([Constraint::Percentage(100)])
            .split(size)
    };

    // ── Left side: chat + input + status + mode hint ──
    // Layout matches Python CodeFlow: chat on top, input/status/hint at bottom
    let left_chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Min(5),       // chat area (takes remaining space)
            Constraint::Length(1),    // input area (single line, prefix + content)
            Constraint::Length(1),    // status bar (context, verify, progress)
            Constraint::Length(1),    // mode hint line
        ])
        .split(main_chunks[0]);

    // Store layout regions for mouse hit-testing
    app.chat_rect = left_chunks[0];
    app.input_rect = left_chunks[1];
    app.status_rect = left_chunks[2];

    // ── Chat area ──
    let mode_label = app.status.mode();
    let chat_block = Block::default()
        .borders(Borders::TOP)
        .title(format!(" CodeFlow v{} [{}] ", crate::VERSION, mode_label))
        .title_style(Style::default().fg(Color::Cyan))
        .border_style(Style::default().fg(Color::DarkGray));
    let chat_lines = app.chat.render();
    let chat = Paragraph::new(chat_lines)
        .block(chat_block)
        .wrap(Wrap { trim: false })
        .scroll((app.chat.scroll_offset(), 0));
    f.render_widget(chat, left_chunks[0]);

    // ── Completion dropdown (overlay) ──
    if app.completion.is_visible() {
        let completion_lines = app.completion.render();
        let completion_height = completion_lines.len().min(8) as u16;
        if completion_height > 0 {
            let completion_rect = Rect {
                x: left_chunks[1].x,
                y: left_chunks[1].y.saturating_sub(completion_height),
                width: left_chunks[1].width.min(60),
                height: completion_height,
            };
            f.render_widget(Clear, completion_rect);
            let completion_block = Block::default()
                .borders(Borders::ALL)
                .border_style(Style::default().fg(Color::Rgb(38, 50, 68)))
                .style(Style::default().bg(Color::Rgb(17, 24, 39)));
            let completion = Paragraph::new(completion_lines)
                .block(completion_block)
                .wrap(Wrap { trim: false });
            f.render_widget(completion, completion_rect);
        }
    }

    // ── Input area (single line: prefix + content) ──
    let prefix = app.input.mode().prefix();
    let prefix_style = match app.input.mode() {
        InputMode::Prompt => Style::default().fg(Color::Rgb(143, 168, 199)),
        InputMode::Command => Style::default().fg(Color::Rgb(121, 199, 255)),
        InputMode::Shell => Style::default().fg(Color::Rgb(243, 195, 122)),
    };

    let input_row = Layout::default()
        .direction(Direction::Horizontal)
        .constraints([Constraint::Length(3), Constraint::Min(1)])
        .split(left_chunks[1]);

    // Prefix
    let prefix_widget = Paragraph::new(Span::styled(
        format!(" {prefix}"),
        prefix_style.add_modifier(Modifier::BOLD),
    ))
    .style(Style::default().bg(Color::Rgb(16, 24, 38)));
    f.render_widget(prefix_widget, input_row[0]);

    // Input content
    let input_block = Block::default()
        .borders(Borders::NONE)
        .style(Style::default().bg(Color::Rgb(16, 24, 38)));
    let input_content = Paragraph::new(app.input.content())
        .style(Style::default().fg(Color::Rgb(230, 237, 247)))
        .block(input_block);
    f.render_widget(input_content, input_row[1]);

    // Cursor position
    let cursor_x = input_row[1].x + app.input.cursor_offset() as u16;
    let cursor_y = input_row[1].y;
    f.set_cursor_position((cursor_x, cursor_y));

    // ── Status bar (context, verify, progress) — at bottom ──
    let status_line = app.status.render();
    f.render_widget(Paragraph::new(status_line), left_chunks[2]);

    // ── Mode hint line ──
    let mode_hint = build_mode_hint(&app);
    let hint = Paragraph::new(Span::styled(mode_hint, Style::default().fg(Color::Rgb(100, 117, 139))))
        .style(Style::default().bg(Color::Rgb(11, 15, 20)));
    f.render_widget(hint, left_chunks[3]);

    // ── Sidebar ──
    if show_sidebar {
        let sidebar_chunks = Layout::default()
            .direction(Direction::Vertical)
            .constraints([
                Constraint::Length(1),  // title
                Constraint::Length(1),  // tabs
                Constraint::Min(5),     // content
            ])
            .split(main_chunks[1]);

        app.sidebar_rect = sidebar_chunks[1]; // Tab area for click detection

        // Title
        let title = Paragraph::new(Span::styled(
            " Agent",
            Style::default().fg(Color::Rgb(230, 237, 247)).add_modifier(Modifier::BOLD),
        ))
        .style(Style::default().bg(Color::Rgb(17, 24, 39)));
        f.render_widget(title, sidebar_chunks[0]);

        // Tabs
        let tab_spans = app.sidebar.render_tabs();
        let tabs = Paragraph::new(Line::from(tab_spans))
            .style(Style::default().bg(Color::Rgb(15, 23, 35)));
        f.render_widget(tabs, sidebar_chunks[1]);

        // Content
        let stats = app.stats.snapshot();
        let sidebar_content = app.sidebar.render_content(&app.model_name, &stats, app.status.mode());
        let sidebar_block = Block::default()
            .borders(Borders::TOP)
            .border_style(Style::default().fg(Color::Rgb(31, 41, 55)))
            .style(Style::default().bg(Color::Rgb(17, 24, 39)));
        let sidebar = Paragraph::new(sidebar_content)
            .block(sidebar_block)
            .wrap(Wrap { trim: false });
        f.render_widget(sidebar, sidebar_chunks[2]);
    }
}

fn build_mode_hint(app: &App) -> String {
    let mode_label = app.status.mode();
    let input_label = app.input.mode().label();
    let model_part = if app.model_name.is_empty() {
        String::new()
    } else {
        format!(" · {}", app.model_name)
    };
    format!("{mode_label} · {input_label} · Shift+Tab mode{model_part}")
}

// ── Key handling ────────────────────────────────────────────────────

fn handle_key(key: KeyEvent, app: &mut App, command_registry: &crate::commands::CommandRegistry) {
    // If completion is visible, handle completion-specific keys first
    if app.completion.is_visible() {
        match key.code {
            KeyCode::Up => {
                app.completion.select_prev();
                return;
            }
            KeyCode::Down => {
                app.completion.select_next();
                return;
            }
            KeyCode::Tab | KeyCode::Enter => {
                if let Some(selected) = app.completion.get_selected() {
                    app.input.clear();
                    for c in selected.chars() {
                        app.input.insert_char(c);
                    }
                    app.input.insert_char(' ');
                    app.input.set_mode(InputMode::Command);
                    app.completion.hide();
                    return;
                }
            }
            KeyCode::Esc => {
                app.completion.hide();
                return;
            }
            _ => {
                app.completion.hide();
                // Continue processing the key for input
            }
        }
    }

    match key.code {
        KeyCode::Char(c) => {
            if key.modifiers.contains(KeyModifiers::CONTROL) {
                match c {
                    'c' => {
                        if app.is_processing {
                            app.cancel_agent();
                        } else {
                            app.running = false;
                        }
                    }
                    _ => {}
                }
            } else {
                // Check for mode switch prefix characters on empty input
                if app.input.try_mode_switch(c) {
                    if app.input.mode() == InputMode::Command {
                        app.completion.show_commands(command_registry, "");
                    }
                    return;
                }
                app.input.insert_char(c);
                // Update completion if in command mode
                if app.input.mode() == InputMode::Command {
                    app.completion.show_commands(command_registry, app.input.content());
                } else {
                    app.completion.hide();
                }
            }
        }
        KeyCode::Enter => {
            if app.is_processing {
                return;
            }
            app.input.submit();
        }
        KeyCode::Backspace => {
            if app.input.backspace_mode_revert() {
                app.completion.hide();
                return;
            }
            app.input.backspace();
            if app.input.mode() == InputMode::Command {
                if app.input.content().is_empty() {
                    app.completion.show_commands(command_registry, "");
                } else {
                    app.completion.show_commands(command_registry, app.input.content());
                }
            }
        }
        KeyCode::Delete => {
            app.input.delete();
        }
        KeyCode::Left => {
            app.input.move_left();
        }
        KeyCode::Right => {
            app.input.move_right();
        }
        KeyCode::Home => {
            app.input.move_home();
        }
        KeyCode::End => {
            app.input.move_end();
        }
        KeyCode::Up => {
            if app.input.content().is_empty() || app.input.mode() == InputMode::Command {
                app.input.history_up();
            } else {
                app.chat.scroll_up(3);
            }
        }
        KeyCode::Down => {
            if app.input.content().is_empty() || app.input.mode() == InputMode::Command {
                app.input.history_down();
            } else {
                app.chat.scroll_down(3);
            }
        }
        KeyCode::PageUp => {
            app.chat.scroll_up(10);
        }
        KeyCode::PageDown => {
            app.chat.scroll_down(10);
        }
        KeyCode::Esc => {
            if app.is_processing {
                app.cancel_agent();
            } else {
                app.input.clear();
                app.completion.hide();
            }
        }
        KeyCode::Tab => {
            app.sidebar.next_tab();
        }
        KeyCode::BackTab => {
            app.toggle_collaboration_mode();
        }
        _ => {}
    }
}

fn handle_mouse(event: MouseEvent, app: &mut App, _size: Rect) {
    match event.kind {
        MouseEventKind::Down(_button) => {
            let col = event.column;
            let row = event.row;

            // Check if click is in sidebar tab area
            if app.sidebar_rect.y == row && col >= app.sidebar_rect.x && col < app.sidebar_rect.x + app.sidebar_rect.width {
                app.sidebar.click_tab(col.saturating_sub(app.sidebar_rect.x), app.sidebar_rect.width);
                return;
            }

            // Check if click is in the chat area — toggle tool group
            if app.chat_rect.contains(Position::new(col, row)) {
                // Calculate which line in the chat content was clicked
                // The chat block has a top border (1 line), so content starts 1 line below
                let content_y = row.saturating_sub(app.chat_rect.y + 1); // +1 for border
                let scroll = app.chat.scroll_offset() as usize;
                // We need to figure out the unscrolled line number
                // This is approximate — for a proper solution we'd need the Paragraph's
                // internal line mapping, but ratatui doesn't expose that.
                // Instead, we calculate based on total rendered lines
                let total_lines = app.chat.total_lines();
                let visible_height = app.chat_rect.height.saturating_sub(2) as usize; // -2 for borders
                let _max_scroll = total_lines.saturating_sub(visible_height);
                let scrolled_line = scroll + content_y as usize;

                // Check if the clicked line corresponds to a tool group header
                if let Some(group_idx) = app.chat.tool_group_at_line(scrolled_line) {
                    app.chat.toggle_tool_group(group_idx);
                }
            }
        }
        MouseEventKind::ScrollUp => {
            // Only scroll if mouse is over the chat area
            app.chat.scroll_up(3);
        }
        MouseEventKind::ScrollDown => {
            app.chat.scroll_down(3);
        }
        _ => {}
    }
}

// ── Main TUI entry point ────────────────────────────────────────────

/// Run the TUI main loop.
pub async fn run_tui(settings: Settings, continue_last: bool) -> Result<()> {
    enable_raw_mode()?;
    let mut stdout = io::stdout();
    execute!(stdout, EnterAlternateScreen, EnableMouseCapture)?;
    let backend = CrosstermBackend::new(stdout);
    let mut terminal = Terminal::new(backend)?;

    let mut runtime = build_runtime_with_continue(settings, std::env::current_dir()?, continue_last)?;
    let model_name = if runtime.model_client.current_model.is_empty() {
        "not set".to_string()
    } else {
        runtime.model_client.current_model.clone()
    };

    let mut app = App::new(runtime.workspace_root.clone());
    let restored = runtime.agent.messages().len();
    if restored > 0 {
        app.chat.add_message("system", &format!("Restored {restored} messages from previous session."));
    }
    app.status.set_model(&model_name);
    app.model_name = model_name;

    // Set initial context token estimate
    let ctx_tokens = runtime.agent.context.estimate_tokens();
    let max_tokens = runtime.agent.context.max_tokens;
    app.status.set_context(ctx_tokens, max_tokens);

    loop {
        terminal.draw(|f| draw(f, &mut app))?;

        // Tick status bar animation
        app.status.tick();

        // Process agent messages
        app.process_agent_messages();

        // Poll events with a short timeout to keep UI responsive
        if event::poll(Duration::from_millis(50))? {
            match event::read()? {
                Event::Key(key) => {
                    handle_key(key, &mut app, &runtime.command_service.registry);
                }
                Event::Mouse(mouse) => {
                    let term_size = terminal.size()?;
                    let rect = Rect::new(0, 0, term_size.width, term_size.height);
                    handle_mouse(mouse, &mut app, rect);
                }
                Event::Resize(width, _height) => {
                    app.narrow_mode = width < NARROW_SCREEN_THRESHOLD;
                }
                _ => {}
            }
        }

        if !app.running {
            break;
        }

        // Check for submitted input
        if let Some(submitted) = app.input.take_submitted() {
            if !submitted.text.is_empty() {
                handle_submitted_input(&mut app, &mut runtime, submitted).await;
                app.chat.scroll_to_bottom();
            }
        }
    }

    // Cleanup
    disable_raw_mode()?;
    execute!(terminal.backend_mut(), LeaveAlternateScreen, DisableMouseCapture)?;
    terminal.show_cursor()?;
    Ok(())
}

/// Handle a submitted user input.
async fn handle_submitted_input(
    app: &mut App,
    runtime: &mut crate::runtime::Runtime,
    submitted: SubmittedInput,
) {
    if submitted.mode == InputMode::Command || submitted.text.starts_with('/') {
        // Execute slash command
        let cmd_text = if submitted.text.starts_with('/') {
            submitted.text.clone()
        } else {
            format!("/{}", submitted.text)
        };
        app.chat.add_message("user", &format!("/{}", submitted.text));
        let execution = runtime.command_service.execute(&cmd_text).await;
        if let Some(result) = execution.result {
            if !result.message.is_empty() {
                app.chat.add_message("system", &result.message);
            }
            if execution.command_name.as_deref() == Some("quit") {
                app.running = false;
            }
        }
    } else if submitted.mode == InputMode::Shell {
        app.chat.add_message("user", &format!("!{}", submitted.text));
        let bash_tool = runtime.tools.get("Bash");
        if let Some(tool) = bash_tool {
            let args = serde_json::json!({ "command": submitted.text });
            let result = tool.execute(args).await.unwrap_or_else(|e| format!("Error: {e}"));
            app.chat.add_message("system", &format!("$ {}\n{}", submitted.text, result));
        }
    } else {
        // Regular prompt - start agent task
        app.chat.add_message("user", &submitted.text);

        // Start the agent in a background task
        let (tx, rx) = mpsc::channel::<AgentMsg>(256);

        app.is_processing = true;
        app.agent_rx = Some(rx);
        app.chat.start_streaming();
        app.status.start_progress(ProgressStatus::Thinking, "Thinking...");
        app.task_start = Some(Instant::now());

        let user_text = submitted.text;
        let auto_compress = runtime.agent.auto_compress;
        let collaboration_mode = runtime.agent.collaboration_mode;

        // Push user message to the runtime's agent context
        runtime.agent.push_user_message(&user_text);
        runtime.agent.reset_cancel();

        let model_client = runtime.model_client.clone();
        let tools = runtime.tools.clone();

        // Send initial context token estimate
        let ctx_tokens = runtime.agent.context.estimate_tokens();
        let max_tokens = runtime.agent.context.max_tokens;
        let _ = tx.try_send(AgentMsg::ContextTokens { current: ctx_tokens, max: max_tokens });

        // Clone the context manager's state for the background task
        let context_snapshot = runtime.agent.context.clone();

        tokio::spawn(async move {
            // Create a new agent with the cloned context
            let mut bg_agent = crate::agent::Agent::with_context(
                context_snapshot,
                tools.clone(),
            );
            bg_agent.auto_compress = auto_compress;
            bg_agent.collaboration_mode = collaboration_mode;
            bg_agent.set_project_context(crate::project_context::ProjectContext::default());

            // Inject plan state before running
            {
                let tool_arc = tools.get_arc("TodoWrite");
                if let Some(todo_arc) = tool_arc {
                    if let Some(todo_tool) = todo_arc.as_ref().as_any().downcast_ref::<crate::tools::TodoWriteTool>() {
                        let todos = todo_tool.get_todos();
                        if !todos.is_empty() {
                            let mut lines = vec!["# Active plan (update with TodoWrite after completing each item)".to_string()];
                            for item in &todos {
                                let icon = if item.status == "completed" { "✔" } else if item.status == "in_progress" { "►" } else { "□" };
                                lines.push(format!("  {icon} {}", item.content));
                            }
                            bg_agent.context.set_plan_text(&lines.join("\n"));
                        }
                    }
                }
            }

            // Run the agent loop
            let mut combined_content = String::new();

            for _ in 0..50 {
                // Sync collaboration mode each iteration (tools may have changed it)
                bg_agent.collaboration_mode = crate::tools::plan_mode::get_shared_mode();

                if bg_agent.auto_compress {
                    bg_agent.context.micro_compact(false);
                    bg_agent.context.prune_tool_outputs(false);
                }

                let allowed = crate::agent::collaboration::get_mode_allowed_tools(
                    bg_agent.collaboration_mode,
                    &tools.list_names(),
                );
                let tool_specs = tools.specs_filtered(allowed.as_deref());
                let model_messages = bg_agent.model_messages();

                let response = match model_client
                    .complete_messages(
                        &model_messages,
                        (!tool_specs.is_empty()).then_some(tool_specs.as_slice()),
                    )
                    .await
                {
                    Ok(r) => r,
                    Err(e) => {
                        let msg = e.to_string();
                        let _ = tx.send(AgentMsg::Error { message: msg }).await;
                        return;
                    }
                };

                // Send content chunk
                if !response.content.is_empty() {
                    let _ = tx.send(AgentMsg::StreamContent { content: response.content.clone() }).await;
                }
                combined_content.push_str(&response.content);

                // Record in agent
                let msg = crate::model::ChatMessage::assistant_with_tool_calls(
                    response.content.clone(),
                    response.raw_tool_calls.clone(),
                );
                bg_agent.push_legacy_message(msg);

                if !response.tool_calls.is_empty() {
                    // Add tool_calls to context
                    let tool_calls_ctx: Vec<crate::agent::context::ToolCall> = response
                        .raw_tool_calls
                        .iter()
                        .filter_map(|tc: &serde_json::Value| {
                            let function = tc.get("function")?;
                            Some(crate::agent::context::ToolCall {
                                id: tc.get("id").and_then(serde_json::Value::as_str)?.to_string(),
                                r#type: "function".to_string(),
                                name: function.get("name").and_then(serde_json::Value::as_str)?.to_string(),
                                arguments: function.get("arguments").and_then(serde_json::Value::as_str).unwrap_or("{}").to_string(),
                            })
                        })
                        .collect();
                    if !tool_calls_ctx.is_empty() {
                        bg_agent.context.add_message(crate::agent::context::Message {
                            role: "assistant".to_string(),
                            content: if response.content.is_empty() { None } else { Some(response.content.clone()) },
                            tool_calls: Some(tool_calls_ctx),
                            tool_call_id: None,
                            reasoning_content: None,
                        });
                    }
                } else if !response.content.is_empty() {
                    bg_agent.context.add_message(crate::agent::context::Message::assistant(&response.content));
                }

                // Update context token estimate
                let ctx_current = bg_agent.context.estimate_tokens();
                let ctx_max = bg_agent.context.max_tokens;
                let _ = tx.try_send(AgentMsg::ContextTokens { current: ctx_current, max: ctx_max });

                if response.tool_calls.is_empty() {
                    let _ = tx.send(AgentMsg::Done { content: combined_content }).await;
                    return;
                }

                // Run tools
                let tool_results = crate::agent::tool_execution::run_tool_batch(
                    &response.tool_calls,
                    &tools,
                    allowed.as_deref(),
                    bg_agent.default_timeout_ms,
                )
                .await;

                for (i, tool_call) in response.tool_calls.iter().enumerate() {
                    let target = extract_tool_target(&tool_call.name, &tool_call.arguments);
                    let _ = tx
                        .send(AgentMsg::ToolStart {
                            call_id: tool_call.id.clone(),
                            name: tool_call.name.clone(),
                            target: target.clone(),
                        })
                        .await;

                    let result: String = tool_results.get(i).cloned().unwrap_or_default();
                    let is_error = result.to_ascii_lowercase().starts_with("error");

                    bg_agent.push_legacy_message(crate::model::ChatMessage::tool_result(
                        tool_call.id.clone(),
                        result.clone(),
                    ));
                    bg_agent
                        .context
                        .add_message(crate::agent::context::Message::tool_result(&tool_call.id, &result));

                    if tool_call.name == "TodoWrite" && !is_error {
                        let _ = tx.send(AgentMsg::TodoResult { content: result.clone() }).await;
                    }

                    let _ = tx
                        .send(AgentMsg::ToolEnd {
                            call_id: tool_call.id.clone(),
                            name: tool_call.name.clone(),
                            result: result.clone(),
                            elapsed_ms: 0.0,
                            is_error,
                        })
                        .await;
                }

                // Update context token estimate after tool results
                let ctx_current = bg_agent.context.estimate_tokens();
                let _ = tx.try_send(AgentMsg::ContextTokens { current: ctx_current, max: ctx_max });
            }

            let _ = tx.send(AgentMsg::Done { content: combined_content }).await;
        });
    }
}

// ── Helpers ─────────────────────────────────────────────────────────

/// Extract a short target description from tool call arguments.
fn extract_tool_target(name: &str, arguments: &str) -> String {
    let Ok(args) = serde_json::from_str::<serde_json::Value>(arguments) else {
        return String::new();
    };

    let target_keys = ["file_path", "path", "command", "pattern", "query", "url", "glob"];
    for key in &target_keys {
        if let Some(value) = args.get(key).and_then(serde_json::Value::as_str) {
            let truncated = if value.len() > 96 {
                format!("{}...", &value[..93])
            } else {
                value.to_string()
            };
            return truncated;
        }
    }

    if name == "Agent" {
        if let Some(desc) = args.get("description").and_then(serde_json::Value::as_str) {
            let truncated = if desc.len() > 96 {
                format!("{}...", &desc[..93])
            } else {
                desc.to_string()
            };
            return truncated;
        }
    }

    if let Some(todos) = args.get("todos").and_then(serde_json::Value::as_array) {
        let count = todos.len();
        return format!("{count} todo{}", if count == 1 { "" } else { "s" });
    }

    String::new()
}
