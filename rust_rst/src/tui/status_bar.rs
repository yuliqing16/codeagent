//! Status bar state — context usage, progress animation, verification.

use ratatui::text::{Line, Span};
use ratatui::style::{Color, Modifier, Style};

/// Status types for the progress animation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProgressStatus {
    Idle,
    Thinking,
    Streaming,
    ToolCall,
    Subagent,
    Cancelled,
}

impl ProgressStatus {
    pub fn color(&self) -> Color {
        match self {
            Self::Thinking => Color::Cyan,
            Self::Streaming => Color::Green,
            Self::ToolCall => Color::Yellow,
            Self::Subagent => Color::Magenta,
            Self::Cancelled => Color::Red,
            Self::Idle => Color::DarkGray,
        }
    }

    pub fn label(&self) -> &'static str {
        match self {
            Self::Idle => "",
            Self::Thinking => "Thinking...",
            Self::Streaming => "Responding...",
            Self::ToolCall => "Tool call",
            Self::Subagent => "SubAgent",
            Self::Cancelled => "Cancelled",
        }
    }
}

/// Manages the status bar state.
#[derive(Debug)]
pub struct StatusBarState {
    /// Model name for display.
    model: String,
    /// Collaboration mode label.
    mode_label: String,
    /// Current tokens in context.
    current_tokens: u64,
    /// Maximum context tokens.
    max_tokens: u64,
    /// Progress status.
    progress_status: ProgressStatus,
    /// Current operation description.
    operation: String,
    /// Elapsed time for the current operation.
    elapsed: std::time::Instant,
    /// Animation frame index.
    frame_index: usize,
    /// Verification status.
    verification_status: String,
}

impl StatusBarState {
    pub fn new() -> Self {
        Self {
            model: String::new(),
            mode_label: "Build".to_string(),
            current_tokens: 0,
            max_tokens: 128000,
            progress_status: ProgressStatus::Idle,
            operation: String::new(),
            elapsed: std::time::Instant::now(),
            frame_index: 0,
            verification_status: "not_run".to_string(),
        }
    }

    pub fn set_model(&mut self, model: &str) {
        self.model = model.to_string();
    }

    pub fn set_mode(&mut self, mode: &str) {
        self.mode_label = mode.to_string();
    }

    pub fn mode(&self) -> &str {
        &self.mode_label
    }

    pub fn set_context(&mut self, current: u64, max: u64) {
        self.current_tokens = current;
        self.max_tokens = max;
    }

    pub fn start_progress(&mut self, status: ProgressStatus, operation: &str) {
        self.progress_status = status;
        self.operation = operation.to_string();
        self.elapsed = std::time::Instant::now();
        self.frame_index = 0;
    }

    pub fn update_progress_status(&mut self, status: ProgressStatus) {
        self.progress_status = status;
    }

    pub fn update_operation(&mut self, operation: &str) {
        self.operation = operation.to_string();
    }

    pub fn stop_progress(&mut self) {
        self.progress_status = ProgressStatus::Idle;
        self.operation.clear();
    }

    pub fn set_processing(&mut self, processing: bool) {
        if processing {
            if self.progress_status == ProgressStatus::Idle {
                self.start_progress(ProgressStatus::Thinking, "Thinking...");
            }
        } else {
            self.stop_progress();
        }
    }

    pub fn set_verification(&mut self, status: &str) {
        self.verification_status = status.to_string();
    }

    /// Get the current progress status.
    pub fn progress_status(&self) -> ProgressStatus {
        self.progress_status
    }

    /// Advance animation frame (call periodically).
    pub fn tick(&mut self) {
        self.frame_index = self.frame_index.wrapping_add(1);
    }

    /// Mode hint for the input area.
    pub fn mode_hint(&self) -> &str {
        &self.mode_label
    }

    /// Render the status bar as a Line.
    pub fn render(&self) -> Line<'_> {
        let mut spans = Vec::new();

        // Context usage
        let pct = if self.max_tokens > 0 {
            self.current_tokens as f64 / self.max_tokens as f64 * 100.0
        } else {
            0.0
        };
        let ctx_color = if pct >= 90.0 {
            Color::Red
        } else if pct >= 70.0 {
            Color::Yellow
        } else {
            Color::Green
        };

        // Bar
        let bar_width = 10usize;
        let filled = (pct / 100.0 * bar_width as f64).round() as usize;
        let filled = filled.min(bar_width);
        let bar: String = "█".repeat(filled) + &"░".repeat(bar_width - filled);
        let current_k = self.current_tokens as f64 / 1000.0;
        let max_k = self.max_tokens as f64 / 1000.0;

        spans.push(Span::styled(
            format!("Context: "),
            Style::default().fg(Color::DarkGray),
        ));
        spans.push(Span::styled(
            format!("{pct:.0}%"),
            Style::default().fg(ctx_color).add_modifier(Modifier::BOLD),
        ));
        spans.push(Span::styled(
            format!(" [{bar}]"),
            Style::default().fg(ctx_color),
        ));
        spans.push(Span::styled(
            format!(" [{current_k:.0}k/{max_k:.0}k]"),
            Style::default().fg(ctx_color),
        ));

        // Separator
        spans.push(Span::styled("  ", Style::default()));

        // Verification
        let verify_color = match self.verification_status.as_str() {
            "passed" => Color::Green,
            "failed" | "timeout" | "error" => Color::Red,
            _ => Color::DarkGray,
        };
        spans.push(Span::styled("Verify: ", Style::default().fg(Color::DarkGray)));
        spans.push(Span::styled(
            self.verification_status.clone(),
            Style::default().fg(verify_color).add_modifier(Modifier::BOLD),
        ));

        // Separator
        spans.push(Span::styled("  ", Style::default()));

        // Progress animation (right side)
        if self.progress_status != ProgressStatus::Idle {
            let frames = ["●", "◐", "◓", "◑", "◒"];
            let marker = frames[self.frame_index % frames.len()];
            let color = self.progress_status.color();
            let elapsed = self.elapsed.elapsed().as_secs_f64();
            let op = if self.operation.is_empty() {
                self.progress_status.label().to_string()
            } else {
                self.operation.clone()
            };
            spans.push(Span::styled(
                format!("{marker} {op}  {elapsed:.1}s"),
                Style::default().fg(color).add_modifier(Modifier::BOLD),
            ));
        }

        Line::from(spans)
    }
}
