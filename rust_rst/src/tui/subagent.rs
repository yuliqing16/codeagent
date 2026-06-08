//! SubAgent Widget - Background subagent cards with status and details.
//!
//! Implements spec 12.3.5: SubAgentWidget for spawn_agent/wait_agents.

use ratatui::text::{Line, Span};
use ratatui::style::{Color, Modifier, Style};
use std::time::{Duration, Instant};

/// Subagent type icons and labels.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SubAgentType {
    GeneralPurpose,
    Explore,
    Plan,
}

impl SubAgentType {
    pub fn icon(&self) -> &'static str {
        match self {
            Self::GeneralPurpose => "🤖",
            Self::Explore => "🔍",
            Self::Plan => "📋",
        }
    }

    pub fn label(&self) -> &'static str {
        match self {
            Self::GeneralPurpose => "general-purpose",
            Self::Explore => "explore",
            Self::Plan => "plan",
        }
    }
}

/// Subagent status.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SubAgentStatus {
    Pending,
    Running,
    Completed,
    Error,
    Timeout,
    Cancelled,
}

impl SubAgentStatus {
    pub fn icon(&self) -> &'static str {
        match self {
            Self::Pending => "○",
            Self::Running => "●",
            Self::Completed => "✓",
            Self::Error => "✗",
            Self::Timeout => "⏱",
            Self::Cancelled => "⊘",
        }
    }

    pub fn color(&self) -> Color {
        match self {
            Self::Pending => Color::DarkGray,
            Self::Running => Color::Yellow,
            Self::Completed => Color::Green,
            Self::Error => Color::Red,
            Self::Timeout => Color::Magenta,
            Self::Cancelled => Color::DarkGray,
        }
    }
}

/// A file reference in the subagent details.
#[derive(Debug, Clone)]
pub struct FileReference {
    pub path: String,
    pub action: String, // "read" or "changed"
}

/// State of the subagent widget.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SubAgentDetailTab {
    Activity,
    FilesRead,
    FilesChanged,
    Result,
}

/// Subagent widget for displaying background agent status.
#[derive(Debug)]
pub struct SubAgentWidget {
    pub id: String,
    pub agent_type: SubAgentType,
    pub description: String,
    pub status: SubAgentStatus,
    pub turn: usize,
    pub max_turns: usize,
    pub start_time: Option<Instant>,
    pub end_time: Option<Instant>,
    pub expanded: bool,
    pub detail_tab: SubAgentDetailTab,
    pub activity_log: Vec<String>,
    pub files_read: Vec<FileReference>,
    pub files_changed: Vec<FileReference>,
    pub result_preview: Option<String>,
}

impl SubAgentWidget {
    pub fn new(id: String, agent_type: SubAgentType, description: String, max_turns: usize) -> Self {
        Self {
            id,
            agent_type,
            description,
            status: SubAgentStatus::Pending,
            turn: 0,
            max_turns,
            start_time: None,
            end_time: None,
            expanded: false,
            detail_tab: SubAgentDetailTab::Activity,
            activity_log: Vec::new(),
            files_read: Vec::new(),
            files_changed: Vec::new(),
            result_preview: None,
        }
    }

    /// Update status to running.
    pub fn start(&mut self) {
        self.status = SubAgentStatus::Running;
        self.start_time = Some(Instant::now());
    }

    /// Update status to completed.
    pub fn complete(&mut self, result: Option<String>) {
        self.status = SubAgentStatus::Completed;
        self.end_time = Some(Instant::now());
        self.result_preview = result;
    }

    /// Update status to error.
    pub fn error(&mut self, error_msg: &str) {
        self.status = SubAgentStatus::Error;
        self.end_time = Some(Instant::now());
        self.result_preview = Some(format!("Error: {}", error_msg));
    }

    /// Update status to timeout.
    pub fn timeout(&mut self) {
        self.status = SubAgentStatus::Timeout;
        self.end_time = Some(Instant::now());
    }

    /// Update status to cancelled.
    pub fn cancel(&mut self) {
        self.status = SubAgentStatus::Cancelled;
        self.end_time = Some(Instant::now());
    }

    /// Increment turn counter.
    pub fn increment_turn(&mut self) {
        self.turn += 1;
    }

    /// Add an activity log entry.
    pub fn add_activity(&mut self, entry: String) {
        self.activity_log.push(entry);
        // Keep only last 50 entries
        if self.activity_log.len() > 50 {
            self.activity_log.remove(0);
        }
    }

    /// Add a file read reference.
    pub fn add_file_read(&mut self, path: String) {
        self.files_read.push(FileReference { path, action: "read".to_string() });
        // Keep only last 5
        if self.files_read.len() > 5 {
            self.files_read.remove(0);
        }
    }

    /// Add a file changed reference.
    pub fn add_file_changed(&mut self, path: String) {
        self.files_changed.push(FileReference { path, action: "changed".to_string() });
        // Keep only last 5
        if self.files_changed.len() > 5 {
            self.files_changed.remove(0);
        }
    }

    /// Toggle expanded state.
    pub fn toggle_expanded(&mut self) {
        self.expanded = !self.expanded;
    }

    /// Navigate to next detail tab.
    pub fn next_detail_tab(&mut self) {
        self.detail_tab = match self.detail_tab {
            SubAgentDetailTab::Activity => SubAgentDetailTab::FilesRead,
            SubAgentDetailTab::FilesRead => SubAgentDetailTab::FilesChanged,
            SubAgentDetailTab::FilesChanged => SubAgentDetailTab::Result,
            SubAgentDetailTab::Result => SubAgentDetailTab::Activity,
        };
    }

    /// Get elapsed time as formatted string.
    pub fn elapsed_string(&self) -> String {
        let duration = match (self.start_time, self.end_time) {
            (Some(start), Some(end)) => end.duration_since(start),
            (Some(start), None) => start.elapsed(),
            _ => return String::from("0s"),
        };
        format_duration(duration)
    }

    /// Render the widget as lines.
    pub fn render(&self) -> Vec<Line<'_>> {
        let mut lines = Vec::new();

        // Summary line
        let status_icon = self.status.icon();
        let type_icon = self.agent_type.icon();
        let type_label = self.agent_type.label();
        let elapsed = self.elapsed_string();
        
        let summary = format!(
            "{} {} {}: {}  turn {}/{}  {}s",
            status_icon, type_icon, type_label, self.description, self.turn, self.max_turns, elapsed
        );

        let status_style = Style::default().fg(self.status.color());
        lines.push(Line::from(Span::styled(summary, status_style)));

        // Expanded details
        if self.expanded {
            // Tab bar
            let tabs = ["Activity", "Files Read", "Files Changed", "Result"];
            let tab_styles: Vec<Style> = tabs.iter().enumerate().map(|(i, _)| {
                let tab = match i {
                    0 => &self.detail_tab == &SubAgentDetailTab::Activity,
                    1 => &self.detail_tab == &SubAgentDetailTab::FilesRead,
                    2 => &self.detail_tab == &SubAgentDetailTab::FilesChanged,
                    _ => &self.detail_tab == &SubAgentDetailTab::Result,
                };
                if *tab {
                    Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD)
                } else {
                    Style::default().fg(Color::DarkGray)
                }
            }).collect::<Vec<_>>();

            let tab_line = Line::from(vec![
                Span::styled("  [", Style::default()),
                Span::styled(tabs[0], tab_styles[0]),
                Span::styled("] [", Style::default()),
                Span::styled(tabs[1], tab_styles[1]),
                Span::styled("] [", Style::default()),
                Span::styled(tabs[2], tab_styles[2]),
                Span::styled("] [", Style::default()),
                Span::styled(tabs[3], tab_styles[3]),
                Span::styled("]", Style::default()),
            ]);
            lines.push(tab_line);

            // Tab content
            match self.detail_tab {
                SubAgentDetailTab::Activity => {
                    if self.activity_log.is_empty() {
                        lines.push(Line::from(Span::styled(
                            "    No activity yet...",
                            Style::default().fg(Color::DarkGray),
                        )));
                    } else {
                        for entry in &self.activity_log {
                            lines.push(Line::from(Span::styled(
                                format!("    {}", entry),
                                Style::default().fg(Color::White),
                            )));
                        }
                    }
                }
                SubAgentDetailTab::FilesRead => {
                    if self.files_read.is_empty() {
                        lines.push(Line::from(Span::styled(
                            "    No files read",
                            Style::default().fg(Color::DarkGray),
                        )));
                    } else {
                        for file in &self.files_read {
                            lines.push(Line::from(Span::styled(
                                format!("    📄 {}", file.path),
                                Style::default().fg(Color::White),
                            )));
                        }
                    }
                }
                SubAgentDetailTab::FilesChanged => {
                    if self.files_changed.is_empty() {
                        lines.push(Line::from(Span::styled(
                            "    No files changed",
                            Style::default().fg(Color::DarkGray),
                        )));
                    } else {
                        for file in &self.files_changed {
                            lines.push(Line::from(Span::styled(
                                format!("    ✏️ {}", file.path),
                                Style::default().fg(Color::Yellow),
                            )));
                        }
                    }
                }
                SubAgentDetailTab::Result => {
                    match &self.result_preview {
                        Some(result) => {
                            for line in result.lines().take(10) {
                                lines.push(Line::from(Span::styled(
                                    format!("    {}", line),
                                    Style::default().fg(Color::Green),
                                )));
                            }
                            if result.lines().count() > 10 {
                                lines.push(Line::from(Span::styled(
                                    format!("    ... ({} more lines)", result.lines().count() - 10),
                                    Style::default().fg(Color::DarkGray),
                                )));
                            }
                        }
                        None => {
                            lines.push(Line::from(Span::styled(
                                "    No result yet",
                                Style::default().fg(Color::DarkGray),
                            )));
                        }
                    }
                }
            }

            // Help text
            lines.push(Line::from(Span::styled(
                "    Tab switch · Click to collapse",
                Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
            )));
        }

        lines
    }
}

fn format_duration(duration: Duration) -> String {
    let secs = duration.as_secs();
    if secs < 60 {
        format!("{}s", secs)
    } else if secs < 3600 {
        format!("{}m {}s", secs / 60, secs % 60)
    } else {
        format!("{}h {}m", secs / 3600, (secs % 3600) / 60)
    }
}
