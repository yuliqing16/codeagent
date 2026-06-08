//! Chat state and rendering - streaming support, tool call groups, plan cards.

use ratatui::text::{Line, Span};
use ratatui::style::{Color, Modifier, Style};

use super::decision::DecisionSelectorWidget;
use super::subagent::SubAgentWidget;

/// Maximum characters of a tool result to display inline (collapsed).
const MAX_TOOL_RESULT_CHARS: usize = 120;
/// Maximum characters of a tool result to display when expanded.
const MAX_TOOL_RESULT_EXPANDED_CHARS: usize = 500;

// ── Chat entry types ────────────────────────────────────────────────

/// A single entry in the chat history.
#[derive(Debug, Clone)]
pub enum ChatEntry {
    /// A regular user/assistant/system message.
    Message {
        role: String,
        content: String,
    },
    /// A streaming assistant message being built.
    Streaming {
        content: String,
        thinking: String,
    },
    /// A tool call group (consecutive tool calls collapsed into one block).
    ToolGroup(ToolCallGroup),
    /// A plan card (TodoWrite result).
    PlanCard {
        title: String,
        content: String,
    },
    /// A decision selector widget (Plan mode decisions).
    Decision(DecisionSelectorWidget),
    /// A subagent card (background spawn_agent/wait_agents).
    SubAgent(SubAgentWidget),
}

// ── Tool call ───────────────────────────────────────────────────────

/// Status of a single tool call.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ToolCallStatus {
    Running,
    Success,
    Error,
}

/// A single tool call within a group.
#[derive(Debug, Clone)]
pub struct ToolCallEntry {
    pub call_id: String,
    pub name: String,
    pub target: String,
    pub status: ToolCallStatus,
    pub elapsed_ms: f64,
    pub result_preview: String,
    pub expanded: bool,
}

/// A collapsible group of consecutive tool calls.
#[derive(Debug, Clone)]
pub struct ToolCallGroup {
    pub calls: Vec<ToolCallEntry>,
    pub expanded: bool,
}

impl ToolCallGroup {
    pub fn new() -> Self {
        Self {
            calls: Vec::new(),
            expanded: false,
        }
    }

    /// Add a tool call to the group.
    pub fn add(&mut self, call: ToolCallEntry) {
        self.calls.push(call);
    }

    /// Overall status: running if any running, error if any error, else success.
    pub fn overall_status(&self) -> ToolCallStatus {
        if self.calls.iter().any(|c| c.status == ToolCallStatus::Running) {
            return ToolCallStatus::Running;
        }
        if self.calls.iter().any(|c| c.status == ToolCallStatus::Error) {
            return ToolCallStatus::Error;
        }
        ToolCallStatus::Success
    }

    /// Number of running tool calls.
    pub fn running_count(&self) -> usize {
        self.calls.iter().filter(|c| c.status == ToolCallStatus::Running).count()
    }

    /// Number of lines this group will render (used for click-to-expand hit testing).
    pub fn rendered_line_count(&self) -> usize {
        if self.expanded {
            1 + self.calls.len()  // header + each call
        } else {
            1  // just header
        }
    }

    /// Render the group as Lines.
    pub fn render(&self) -> Vec<Line<'_>> {
        let mut lines = Vec::new();
        let status = self.overall_status();

        // Header line
        let icon = if self.expanded { "▾" } else { "▸" };
        let count = self.calls.len();

        // Build name summary: deduplicate and show distinct names
        let mut seen_names = Vec::<&str>::new();
        for call in &self.calls {
            if !seen_names.contains(&call.name.as_str()) {
                seen_names.push(call.name.as_str());
            }
        }
        let name_str = seen_names.join(", ");
        let suffix = if seen_names.len() > 3 { format!(" +{}", seen_names.len() - 3) } else { String::new() };

        let status_style = match status {
            ToolCallStatus::Running => Style::default().fg(Color::Yellow),
            ToolCallStatus::Success => Style::default().fg(Color::Green),
            ToolCallStatus::Error => Style::default().fg(Color::Red),
        };

        let running_part = if self.running_count() > 0 {
            format!(" · {} running", self.running_count())
        } else {
            String::new()
        };

        let header = format!("{icon} Tools {count} {name_str}{suffix}{running_part}");
        lines.push(Line::from(Span::styled(header, status_style)));

        // If expanded, show each call with result details
        if self.expanded {
            for call in &self.calls {
                let call_icon = match call.status {
                    ToolCallStatus::Running => "●",
                    ToolCallStatus::Success => "✓",
                    ToolCallStatus::Error => "✗",
                };
                let call_style = match call.status {
                    ToolCallStatus::Running => Style::default().fg(Color::Yellow),
                    ToolCallStatus::Success => Style::default().fg(Color::Green),
                    ToolCallStatus::Error => Style::default().fg(Color::Red),
                };
                let target_part = if call.target.is_empty() {
                    String::new()
                } else {
                    format!(" {}", truncate_str(&call.target, 60))
                };
                if call.status == ToolCallStatus::Running {
                    lines.push(Line::from(Span::styled(
                        format!("  {call_icon} {}{target_part} running", call.name),
                        call_style,
                    )));
                } else {
                    let elapsed = if call.elapsed_ms > 0.0 {
                        format!("{:.1}ms", call.elapsed_ms)
                    } else {
                        String::new()
                    };
                    // Show the result preview for the expanded view
                    let preview = truncate_str(&call.result_preview, MAX_TOOL_RESULT_EXPANDED_CHARS);
                    lines.push(Line::from(vec![
                        Span::styled(format!("  {call_icon} "), call_style),
                        Span::styled(format!("{name}{target_part}", name = call.name), Style::default().fg(Color::White)),
                        Span::styled(format!(" {elapsed}"), Style::default().fg(Color::DarkGray)),
                    ]));
                    // Show result on separate lines for readability
                    if !preview.is_empty() {
                        for result_line in preview.lines().take(8) {
                            lines.push(Line::from(Span::styled(
                                format!("    {}", result_line),
                                Style::default().fg(Color::Rgb(180, 190, 200)),
                            )));
                        }
                        let total_lines = preview.lines().count();
                        if total_lines > 8 {
                            lines.push(Line::from(Span::styled(
                                format!("    ... ({} more lines)", total_lines - 8),
                                Style::default().fg(Color::DarkGray),
                            )));
                        }
                    }
                }
            }
        }
        lines
    }
}

// ── Chat state ──────────────────────────────────────────────────────

/// Manages chat history with scrolling and streaming.
#[derive(Debug)]
pub struct ChatState {
    entries: Vec<ChatEntry>,
    scroll: u16,
}

impl ChatState {
    pub fn new() -> Self {
        Self {
            entries: Vec::new(),
            scroll: 0,
        }
    }

    /// Add a regular message.
    pub fn add_message(&mut self, role: &str, content: &str) {
        self.entries.push(ChatEntry::Message {
            role: role.to_string(),
            content: content.to_string(),
        });
    }

    /// Start a streaming assistant message.
    pub fn start_streaming(&mut self) {
        // Remove any existing streaming entry
        self.entries.retain(|e| !matches!(e, ChatEntry::Streaming { .. }));
        self.entries.push(ChatEntry::Streaming {
            content: String::new(),
            thinking: String::new(),
        });
    }

    /// Append content to the current streaming message.
    pub fn append_streaming(&mut self, content: &str) {
        if let Some(ChatEntry::Streaming { content: ref mut c, .. }) = self.entries.last_mut() {
            c.push_str(content);
        }
    }

    /// Append thinking content to the current streaming message.
    pub fn append_thinking(&mut self, thinking: &str) {
        if let Some(ChatEntry::Streaming { thinking: ref mut t, .. }) = self.entries.last_mut() {
            t.push_str(thinking);
        }
    }

    /// Finalize the streaming message into a regular assistant message.
    pub fn finish_streaming(&mut self) -> Option<String> {
        // Find and extract the streaming entry
        let idx = self.entries.iter().position(|e| matches!(e, ChatEntry::Streaming { .. }))?;
        if let ChatEntry::Streaming { content, thinking } = self.entries.remove(idx) {
            let full = if thinking.is_empty() {
                content.clone()
            } else {
                format!("[Thinking]\n{thinking}\n\n[Response]\n{content}")
            };
            self.entries.insert(idx, ChatEntry::Message {
                role: "assistant".to_string(),
                content: full,
            });
            Some(content)
        } else {
            None
        }
    }

    /// Add a tool call entry to the last tool group, or create a new one if needed.
    /// Consecutive tool calls are grouped together (matching Python CodeFlow behavior).
    pub fn add_tool_call_entry(&mut self, entry: ToolCallEntry) {
        // Check if the last entry is a ToolGroup that is not yet finalized
        // (i.e., it still has running calls, or was just created)
        if let Some(ChatEntry::ToolGroup(group)) = self.entries.last_mut() {
            // Only append to the same group if the group still has running calls
            // or if no streaming message has been added since the last group
            if group.calls.iter().any(|c| c.status == ToolCallStatus::Running) {
                group.calls.push(entry);
                return;
            }
        }
        // Create a new group
        let mut group = ToolCallGroup::new();
        group.calls.push(entry);
        self.entries.push(ChatEntry::ToolGroup(group));
    }

    /// Add a plan card.
    pub fn add_plan_card(&mut self, title: &str, content: &str) {
        self.entries.push(ChatEntry::PlanCard {
            title: title.to_string(),
            content: content.to_string(),
        });
    }

    /// Add a decision selector widget.
    pub fn add_decision(&mut self, widget: DecisionSelectorWidget) {
        self.entries.push(ChatEntry::Decision(widget));
    }

    /// Add a subagent card.
    pub fn add_subagent(&mut self, widget: SubAgentWidget) {
        self.entries.push(ChatEntry::SubAgent(widget));
    }

    /// Get the last decision widget for activation.
    pub fn last_decision_mut(&mut self) -> Option<&mut DecisionSelectorWidget> {
        self.entries.iter_mut().rev().find_map(|e| {
            if let ChatEntry::Decision(d) = e {
                Some(d)
            } else {
                None
            }
        })
    }

    /// Get the last subagent widget for updates.
    pub fn last_subagent_mut(&mut self) -> Option<&mut SubAgentWidget> {
        self.entries.iter_mut().rev().find_map(|e| {
            if let ChatEntry::SubAgent(s) = e {
                Some(s)
            } else {
                None
            }
        })
    }

    /// Get the last tool group (if any) for updating tool calls.
    pub fn last_tool_group_mut(&mut self) -> Option<&mut ToolCallGroup> {
        self.entries.iter_mut().rev().find_map(|e| {
            if let ChatEntry::ToolGroup(g) = e {
                Some(g)
            } else {
                None
            }
        })
    }

    /// Close the current tool group so the next tool call starts a new group.
    pub fn close_tool_group(&mut self) {
        // No-op: the group is already in entries; next add_tool_group creates a new one.
    }

    /// Update the last tool call in the last tool group (used when tool_end arrives).
    /// Uses call_id for more precise matching when available.
    pub fn update_last_tool_call(&mut self, name: &str, is_error: bool, elapsed_ms: f64, result: &str) {
        // Find the last tool group
        for entry in self.entries.iter_mut().rev() {
            if let ChatEntry::ToolGroup(group) = entry {
                // Find the last running call with matching name
                if let Some(call) = group.calls.iter_mut().rev().find(|c| c.name == name && c.status == ToolCallStatus::Running) {
                    call.status = if is_error { ToolCallStatus::Error } else { ToolCallStatus::Success };
                    call.elapsed_ms = elapsed_ms;
                    call.result_preview = result.to_string();  // Store full result, truncate in render
                }
                break;
            }
        }
    }

    /// Toggle expansion of the tool group at the given index.
    pub fn toggle_tool_group(&mut self, group_idx: usize) {
        let mut count = 0;
        for entry in &mut self.entries {
            if let ChatEntry::ToolGroup(g) = entry {
                if count == group_idx {
                    g.expanded = !g.expanded;
                    break;
                }
                count += 1;
            }
        }
    }

    /// Calculate which tool group a clicked line belongs to.
    /// Returns the group index if the click hits a tool group header line.
    pub fn tool_group_at_line(&self, clicked_line: usize) -> Option<usize> {
        let mut line_offset = 0;
        let mut group_count = 0;
        for entry in &self.entries {
            match entry {
                ChatEntry::Message { content, .. } => {
                    let lines_count = content.lines().count().max(1) + 1; // +1 for blank separator
                    line_offset += lines_count;
                }
                ChatEntry::Streaming { content, thinking } => {
                    let mut lines_count = 0;
                    if !thinking.is_empty() {
                        lines_count += 1 + thinking.lines().count() + 1; // header + thinking + blank
                    }
                    if !content.is_empty() {
                        lines_count += 1 + content.lines().count(); // header + content
                    } else if thinking.is_empty() {
                        lines_count += 1; // placeholder
                    }
                    lines_count += 1; // blank separator
                    line_offset += lines_count;
                }
                ChatEntry::ToolGroup(group) => {
                    let group_lines = group.render().len();
                    // The header is always the first line of the group
                    if clicked_line == line_offset {
                        return Some(group_count);
                    }
                    line_offset += group_lines + 1; // +1 for blank separator
                    group_count += 1;
                }
                ChatEntry::PlanCard { title: _, content } => {
                    let lines_count = 1 + content.lines().count() + 1 + 1; // top border + content + bottom border + blank
                    line_offset += lines_count;
                }
                ChatEntry::Decision(decision) => {
                    let decision_lines = decision.render().len();
                    line_offset += decision_lines + 1;
                }
                ChatEntry::SubAgent(subagent) => {
                    let subagent_lines = subagent.render().len();
                    line_offset += subagent_lines + 1;
                }
            }
        }
        None
    }

    /// Get the total rendered line count.
    pub fn total_lines(&self) -> usize {
        self.render().len()
    }

    /// Scroll up by the given number of lines.
    pub fn scroll_up(&mut self, amount: u16) {
        self.scroll = self.scroll.saturating_add(amount);
    }

    /// Scroll down by the given number of lines.
    pub fn scroll_down(&mut self, amount: u16) {
        self.scroll = self.scroll.saturating_sub(amount);
    }

    /// Reset scroll to the bottom.
    pub fn scroll_to_bottom(&mut self) {
        self.scroll = 0;
    }

    /// Get the current scroll offset.
    pub fn scroll_offset(&self) -> u16 {
        self.scroll
    }

    /// Clear all entries.
    pub fn clear(&mut self) {
        self.entries.clear();
        self.scroll = 0;
    }

    /// Render all entries as Lines for the Paragraph widget.
    pub fn render(&self) -> Vec<Line<'_>> {
        let mut lines = Vec::new();
        for entry in &self.entries {
            match entry {
                ChatEntry::Message { role, content } => {
                    let (prefix, prefix_style) = match role.as_str() {
                        "user" => ("> ", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD)),
                        "assistant" => ("◆ ", Style::default().fg(Color::Green)),
                        "tool" => ("│ ", Style::default().fg(Color::Yellow)),
                        "system" => ("ℹ ", Style::default().fg(Color::Magenta)),
                        _ => ("  ", Style::default()),
                    };
                    let content_style = match role.as_str() {
                        "system" | "tool" => Style::default().fg(Color::DarkGray),
                        _ => Style::default().fg(Color::White),
                    };
                    for (i, line) in content.lines().enumerate() {
                        if i == 0 {
                            lines.push(Line::from(vec![
                                Span::styled(prefix.to_string(), prefix_style),
                                Span::styled(line.to_string(), content_style),
                            ]));
                        } else {
                            lines.push(Line::from(Span::styled(line.to_string(), content_style)));
                        }
                    }
                    // Blank line between messages
                    lines.push(Line::from(""));
                }
                ChatEntry::Streaming { content, thinking } => {
                    if !thinking.is_empty() {
                        lines.push(Line::from(Span::styled(
                            "💭 Thinking...".to_string(),
                            Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
                        )));
                        for line in thinking.lines() {
                            lines.push(Line::from(Span::styled(
                                line.to_string(),
                                Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
                            )));
                        }
                        lines.push(Line::from(""));
                    }
                    if !content.is_empty() {
                        lines.push(Line::from(Span::styled(
                            "◆ ".to_string(),
                            Style::default().fg(Color::Green),
                        )));
                        for line in content.lines() {
                            lines.push(Line::from(Span::styled(
                                line.to_string(),
                                Style::default().fg(Color::White),
                            )));
                        }
                    } else if thinking.is_empty() {
                        // Show a subtle placeholder while waiting
                        lines.push(Line::from(Span::styled(
                            "◆ ...".to_string(),
                            Style::default().fg(Color::Green),
                        )));
                    }
                    lines.push(Line::from(""));
                }
                ChatEntry::ToolGroup(group) => {
                    lines.extend(group.render());
                    lines.push(Line::from(""));
                }
                ChatEntry::PlanCard { title, content } => {
                    lines.push(Line::from(Span::styled(
                        format!("┌─ {title} ─"),
                        Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
                    )));
                    for line in content.lines() {
                        lines.push(Line::from(Span::styled(
                            format!("│ {line}"),
                            Style::default().fg(Color::White),
                        )));
                    }
                    lines.push(Line::from(Span::styled(
                        "└─────".to_string(),
                        Style::default().fg(Color::Cyan),
                    )));
                    lines.push(Line::from(""));
                }
                ChatEntry::Decision(decision) => {
                    lines.extend(decision.render());
                    lines.push(Line::from(""));
                }
                ChatEntry::SubAgent(subagent) => {
                    lines.extend(subagent.render());
                    lines.push(Line::from(""));
                }
            }
        }
        lines
    }
}

// ── Helpers ─────────────────────────────────────────────────────────

fn truncate_str(s: &str, max: usize) -> String {
    let single_line: String = s.split_whitespace().collect::<Vec<_>>().join(" ");
    if single_line.len() <= max {
        single_line
    } else {
        format!("{}...", &single_line[..max.saturating_sub(3).min(single_line.len())])
    }
}
