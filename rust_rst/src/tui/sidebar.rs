//! Sidebar state — tabbed display with Overview, Files, Activity, Skills.

use ratatui::text::{Line, Span};
use ratatui::style::{Color, Modifier, Style};

use crate::stats::Stats;

/// Sidebar tab identifiers.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SidebarTab {
    Overview,
    Files,
    Activity,
    Skills,
}

impl SidebarTab {
    pub fn label(&self) -> &'static str {
        match self {
            Self::Overview => "Overview",
            Self::Files => "Files",
            Self::Activity => "Activity",
            Self::Skills => "Skills",
        }
    }

    pub fn all() -> &'static [SidebarTab] {
        &[Self::Overview, Self::Files, Self::Activity, Self::Skills]
    }

    pub fn from_index(idx: usize) -> Option<Self> {
        Self::all().get(idx).copied()
    }

    pub fn index(&self) -> usize {
        Self::all().iter().position(|t| t == self).unwrap_or(0)
    }
}

/// Manages sidebar state.
#[derive(Debug)]
pub struct SidebarState {
    active_tab: SidebarTab,
}

impl SidebarState {
    pub fn new() -> Self {
        Self {
            active_tab: SidebarTab::Overview,
        }
    }

    pub fn active_tab(&self) -> SidebarTab {
        self.active_tab
    }

    pub fn set_tab(&mut self, tab: SidebarTab) {
        self.active_tab = tab;
    }

    pub fn next_tab(&mut self) {
        let idx = self.active_tab.index();
        self.active_tab = SidebarTab::from_index((idx + 1) % SidebarTab::all().len()).unwrap_or(SidebarTab::Overview);
    }

    pub fn prev_tab(&mut self) {
        let idx = self.active_tab.index();
        let count = SidebarTab::all().len();
        self.active_tab = SidebarTab::from_index((idx + count - 1) % count).unwrap_or(SidebarTab::Overview);
    }

    /// Handle a mouse click at the given column position within the tab bar.
    /// Each tab takes equal width within the tab bar.
    pub fn click_tab(&mut self, col: u16, tab_bar_width: u16) {
        let tab_count = SidebarTab::all().len() as u16;
        if tab_bar_width == 0 || tab_count == 0 {
            return;
        }
        let tab_width = tab_bar_width / tab_count;
        if tab_width == 0 {
            return;
        }
        let idx = (col / tab_width) as usize;
        if let Some(tab) = SidebarTab::from_index(idx) {
            self.active_tab = tab;
        }
    }

    /// Render the tab bar.
    pub fn render_tabs(&self) -> Vec<Span<'_>> {
        let mut spans = Vec::new();
        for (i, tab) in SidebarTab::all().iter().enumerate() {
            if i > 0 {
                spans.push(Span::styled(" │ ", Style::default().fg(Color::DarkGray)));
            }
            if *tab == self.active_tab {
                spans.push(Span::styled(
                    tab.label().to_string(),
                    Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
                ));
            } else {
                spans.push(Span::styled(
                    tab.label().to_string(),
                    Style::default().fg(Color::DarkGray),
                ));
            }
        }
        spans
    }

    /// Render the active tab content.
    pub fn render_content(&self, model_name: &str, stats: &Stats, mode_label: &str) -> Vec<Line<'_>> {
        match self.active_tab {
            SidebarTab::Overview => self.render_overview(model_name, stats, mode_label),
            SidebarTab::Files => self.render_files(stats),
            SidebarTab::Activity => self.render_activity(stats),
            SidebarTab::Skills => self.render_skills(),
        }
    }

    fn render_overview(&self, model_name: &str, stats: &Stats, mode_label: &str) -> Vec<Line<'_>> {
        let mut lines = Vec::new();

        // Context section
        lines.push(Line::from(Span::styled("Context", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        // Usage bar placeholder (we don't have exact token data here, use stats)
        let pct = 0.0; // Will be updated from actual context
        lines.push(Line::from(Span::styled(
            format!("  {pct:.0}%  tokens"),
            Style::default().fg(Color::Green),
        )));
        lines.push(Line::from(""));

        // Model section
        lines.push(Line::from(Span::styled("Model", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            format!("  Name        {model_name}"),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("  Mode        {mode_label}"),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(""));

        // Session section
        lines.push(Line::from(Span::styled("Session", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            format!("  API requests  {}", stats.api_requests),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("  Tool calls    {}", stats.tool_calls),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("  Files read    {}", stats.files_read),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("  Files written {}", stats.files_written),
            Style::default().fg(Color::White),
        )));

        lines
    }

    fn render_files(&self, stats: &Stats) -> Vec<Line<'_>> {
        let mut lines = Vec::new();
        lines.push(Line::from(Span::styled("File Changes", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            "  No changes tracked",
            Style::default().fg(Color::DarkGray),
        )));
        lines.push(Line::from(""));
        lines.push(Line::from(Span::styled("Files Read", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            format!("  {} files", stats.files_read),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled("Files Written", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            format!("  {} files", stats.files_written),
            Style::default().fg(Color::White),
        )));
        lines
    }

    fn render_activity(&self, stats: &Stats) -> Vec<Line<'_>> {
        let mut lines = Vec::new();
        lines.push(Line::from(Span::styled("API Requests", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            format!("  {} requests", stats.api_requests),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(""));
        lines.push(Line::from(Span::styled("Tokens", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            format!("  Input:  {}", stats.input_tokens),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("  Output: {}", stats.output_tokens),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("  Cached: {}", stats.cached_input_tokens),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(""));
        lines.push(Line::from(Span::styled("Tools", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            format!("  Tool calls: {}", stats.tool_calls),
            Style::default().fg(Color::White),
        )));
        lines
    }

    fn render_skills(&self) -> Vec<Line<'_>> {
        let mut lines = Vec::new();
        lines.push(Line::from(Span::styled("Skills  0", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
        lines.push(Line::from(Span::styled(
            "  No skills loaded",
            Style::default().fg(Color::DarkGray),
        )));
        lines
    }
}
