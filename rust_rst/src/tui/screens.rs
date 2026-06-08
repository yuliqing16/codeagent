//! Modal Screens - Model Select, Endpoint Manager, Settings, Stats.
//!
//! Implements spec 12.4: Modal interfaces for model selection, endpoint management,
//! settings configuration, and statistics display.

use ratatui::text::{Line, Span};
use ratatui::style::{Color, Modifier, Style};
use ratatui::layout::Rect;

// ── Model Select Screen (12.4.1) ─────────────────────────────────────

/// Model entry in the selection list.
#[derive(Debug, Clone)]
pub struct ModelEntry {
    pub id: String,
    pub endpoint_id: Option<String>,
    pub display_name: String,
}

/// State of the model select screen.
#[derive(Debug)]
pub struct ModelSelectScreen {
    pub models: Vec<ModelEntry>,
    pub filtered_models: Vec<ModelEntry>,
    pub search_query: String,
    pub selected_index: usize,
    pub cursor_pos: usize,
}

impl ModelSelectScreen {
    pub fn new() -> Self {
        Self {
            models: Vec::new(),
            filtered_models: Vec::new(),
            search_query: String::new(),
            selected_index: 0,
            cursor_pos: 0,
        }
    }

    /// Set available models and apply filter.
    pub fn set_models(&mut self, models: Vec<ModelEntry>) {
        self.models = models;
        self.apply_filter();
    }

    /// Apply search filter to models.
    pub fn apply_filter(&mut self) {
        if self.search_query.is_empty() {
            self.filtered_models = self.models.clone();
        } else {
            let query = self.search_query.to_lowercase();
            self.filtered_models = self.models
                .iter()
                .filter(|m| m.display_name.to_lowercase().contains(&query))
                .cloned()
                .collect();
        }
        if self.selected_index >= self.filtered_models.len() {
            self.selected_index = self.filtered_models.len().saturating_sub(1);
        }
    }

    /// Add character to search query.
    pub fn add_search_char(&mut self, c: char) {
        self.search_query.insert(self.cursor_pos, c);
        self.cursor_pos += 1;
        self.apply_filter();
    }

    /// Remove last character from search query.
    pub fn remove_search_char(&mut self) {
        if self.cursor_pos > 0 {
            self.cursor_pos -= 1;
            self.search_query.remove(self.cursor_pos);
            self.apply_filter();
        }
    }

    /// Navigate up in model list.
    pub fn navigate_up(&mut self) {
        if self.selected_index > 0 {
            self.selected_index -= 1;
        } else if !self.filtered_models.is_empty() {
            self.selected_index = self.filtered_models.len() - 1;
        }
    }

    /// Navigate down in model list.
    pub fn navigate_down(&mut self) {
        if self.selected_index < self.filtered_models.len().saturating_sub(1) {
            self.selected_index += 1;
        } else if !self.filtered_models.is_empty() {
            self.selected_index = 0;
        }
    }

    /// Get currently selected model.
    pub fn selected_model(&self) -> Option<&ModelEntry> {
        self.filtered_models.get(self.selected_index)
    }

    /// Render the screen as lines within given bounds.
    pub fn render(&self, area: Rect) -> Vec<Line<'_>> {
        let mut lines = Vec::new();

        // Title
        lines.push(Line::from(Span::styled(
            "Select Model".to_string(),
            Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
        )));
        lines.push(Line::from(""));

        // Search box
        let search_prompt = if self.search_query.is_empty() {
            Span::styled("Search models...", Style::default().fg(Color::DarkGray))
        } else {
            Span::styled(self.search_query.clone(), Style::default().fg(Color::White))
        };
        lines.push(Line::from(vec![
            Span::styled("[", Style::default().fg(Color::DarkGray)),
            search_prompt,
            Span::styled("_".repeat(40 - self.search_query.len()), Style::default().fg(Color::DarkGray)),
            Span::styled("]", Style::default().fg(Color::DarkGray)),
        ]));
        lines.push(Line::from(""));

        // Models list or empty message
        if self.filtered_models.is_empty() {
            lines.push(Line::from(Span::styled(
                "(No models selected yet. Use /auth first.)",
                Style::default().fg(Color::DarkGray),
            )));
        } else {
            let max_height = (area.height.saturating_sub(8)) as usize;
            let display_count = self.filtered_models.len().min(max_height);
            let start_idx = if self.selected_index >= display_count / 2 {
                (self.selected_index - display_count / 2).min(self.filtered_models.len() - display_count)
            } else {
                0
            };

            for (i, model) in self.filtered_models.iter().enumerate().skip(start_idx).take(display_count) {
                let is_selected = i == self.selected_index;
                let style = if is_selected {
                    Style::default()
                        .bg(Color::Rgb(31, 48, 80))
                        .fg(Color::White)
                        .add_modifier(Modifier::BOLD)
                } else {
                    Style::default().fg(Color::White)
                };
                lines.push(Line::from(Span::styled(
                    format!("  {}", model.display_name),
                    style,
                )));
            }
        }

        lines.push(Line::from(""));
        lines.push(Line::from(Span::styled(
            "[Cancel]  ↑↓ navigate · Enter select · Esc close",
            Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
        )));

        lines
    }
}

// ── Endpoint Manager Screen (12.4.2) ─────────────────────────────────

/// Endpoint configuration.
#[derive(Debug, Clone)]
pub struct EndpointConfig {
    pub id: String,
    pub name: String,
    pub url: String,
    pub api_key: String,
    pub proto: String, // "Chat Completions" or "Responses"
    pub enabled: bool,
    pub default_model: String,
    pub params: String, // JSON string
    pub selected_models: Vec<String>,
    pub discovered_models: Vec<String>,
}

/// Active panel in endpoint manager.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EndpointPanel {
    List,
    Form,
    Models,
}

/// Input field focus target.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EndpointFormField {
    Id,
    Name,
    Url,
    Key,
    Proto,
    Enabled,
    DefModel,
    Params,
}

/// State of the endpoint manager screen.
#[derive(Debug)]
pub struct EndpointManagerScreen {
    pub endpoints: Vec<EndpointConfig>,
    pub selected_endpoint_idx: usize,
    pub active_panel: EndpointPanel,
    pub form_focus: Option<EndpointFormField>,
    pub dirty: bool,
    pub editing_id: String,
    pub editing_name: String,
    pub editing_url: String,
    pub editing_key: String,
    pub editing_proto: usize, // index in ["Chat Completions", "Responses"]
    pub editing_enabled: bool,
    pub editing_def_model: String,
    pub editing_params: String,
    pub params_expanded: bool,
    pub discovering: bool,
}

const PROTO_OPTIONS: [&str; 2] = ["Chat Completions", "Responses"];

impl EndpointManagerScreen {
    pub fn new() -> Self {
        Self {
            endpoints: Vec::new(),
            selected_endpoint_idx: 0,
            active_panel: EndpointPanel::List,
            form_focus: None,
            dirty: false,
            editing_id: String::new(),
            editing_name: String::new(),
            editing_url: String::new(),
            editing_key: String::new(),
            editing_proto: 0,
            editing_enabled: true,
            editing_def_model: String::new(),
            editing_params: String::new(),
            params_expanded: false,
            discovering: false,
        }
    }

    /// Load endpoints from config.
    pub fn load_endpoints(&mut self, endpoints: Vec<EndpointConfig>) {
        self.endpoints = endpoints;
        if !self.endpoints.is_empty() {
            self.load_endpoint_to_edit(self.selected_endpoint_idx);
        }
    }

    /// Load an endpoint into edit fields.
    fn load_endpoint_to_edit(&mut self, idx: usize) {
        if let Some(ep) = self.endpoints.get(idx) {
            self.editing_id = ep.id.clone();
            self.editing_name = ep.name.clone();
            self.editing_url = ep.url.clone();
            self.editing_key = ep.api_key.clone();
            self.editing_proto = if ep.proto == "Responses" { 1 } else { 0 };
            self.editing_enabled = ep.enabled;
            self.editing_def_model = ep.default_model.clone();
            self.editing_params = ep.params.clone();
            self.dirty = false;
        }
    }

    /// Create a new endpoint.
    pub fn create_new_endpoint(&mut self) {
        let n = self.endpoints.len() + 1;
        let new = EndpointConfig {
            id: format!("endpoint-{}", n),
            name: format!("New Endpoint {}", n),
            url: String::new(),
            api_key: String::new(),
            proto: "Chat Completions".to_string(),
            enabled: true,
            default_model: String::new(),
            params: "{}".to_string(),
            selected_models: Vec::new(),
            discovered_models: Vec::new(),
        };
        self.endpoints.push(new);
        self.selected_endpoint_idx = self.endpoints.len() - 1;
        self.load_endpoint_to_edit(self.selected_endpoint_idx);
        self.dirty = true;
    }

    /// Delete current endpoint.
    pub fn delete_current_endpoint(&mut self) -> bool {
        if self.endpoints.len() <= 1 {
            return false; // Must keep at least one
        }
        self.endpoints.remove(self.selected_endpoint_idx);
        if self.selected_endpoint_idx >= self.endpoints.len() {
            self.selected_endpoint_idx = self.endpoints.len() - 1;
        }
        self.load_endpoint_to_edit(self.selected_endpoint_idx);
        self.dirty = true;
        true
    }

    /// Save current edits.
    pub fn save_current(&mut self) -> Result<(), String> {
        if self.editing_id.is_empty() {
            return Err("ID is required".to_string());
        }
        if self.editing_url.is_empty() {
            return Err("URL is required".to_string());
        }
        // Validate JSON params
        if let Err(e) = serde_json::from_str::<serde_json::Value>(&self.editing_params) {
            return Err(format!("Invalid JSON in params: {}", e));
        }

        if let Some(ep) = self.endpoints.get_mut(self.selected_endpoint_idx) {
            ep.id = self.editing_id.clone();
            ep.name = self.editing_name.clone();
            ep.url = self.editing_url.clone();
            ep.api_key = self.editing_key.clone();
            ep.proto = PROTO_OPTIONS[self.editing_proto].to_string();
            ep.enabled = self.editing_enabled;
            ep.default_model = self.editing_def_model.clone();
            ep.params = self.editing_params.clone();
            self.dirty = false;
        }
        Ok(())
    }

    /// Toggle a model in selected_models.
    pub fn toggle_model_selection(&mut self, model: &str) {
        if let Some(ep) = self.endpoints.get_mut(self.selected_endpoint_idx) {
            if ep.selected_models.contains(&model.to_string()) {
                ep.selected_models.retain(|m| m != model);
            } else {
                ep.selected_models.push(model.to_string());
            }
            self.dirty = true;
        }
    }

    /// Discover models from API.
    pub fn discover_models(&mut self) {
        self.discovering = true;
        // In real implementation, this would call the /v1/models API
        // For now, just simulate
        if let Some(ep) = self.endpoints.get(self.selected_endpoint_idx) {
            if ep.url.contains("openai") {
                if let Some(ep_mut) = self.endpoints.get_mut(self.selected_endpoint_idx) {
                    ep_mut.discovered_models = vec![
                        "gpt-4o".to_string(),
                        "gpt-4o-mini".to_string(),
                        "gpt-4-turbo".to_string(),
                    ];
                }
            }
        }
        self.discovering = false;
    }

    /// Render the screen.
    pub fn render(&self, _area: Rect) -> Vec<Line<'_>> {
        let mut lines = Vec::new();

        // Title
        lines.push(Line::from(Span::styled(
            "Model Endpoints".to_string(),
            Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
        )));
        lines.push(Line::from(""));

        // Two-column layout simulation
        lines.push(Line::from(Span::styled(
            "┌──────────────┐  ┌────────────────────────────────────────────┐",
            Style::default().fg(Color::DarkGray),
        )));

        // Left: Endpoint list
        for (i, ep) in self.endpoints.iter().enumerate() {
            let marker = if i == self.selected_endpoint_idx { "> " } else { "  " };
            let style = if i == self.selected_endpoint_idx {
                Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD)
            } else {
                Style::default().fg(Color::White)
            };
            lines.push(Line::from(Span::styled(
                format!("│ {}{:<12}│", marker, &ep.id),
                style,
            )));
        }
        lines.push(Line::from(Span::styled(
            "│ [+New]       │",
            Style::default().fg(Color::Green),
        )));
        lines.push(Line::from(Span::styled(
            "│ [Delete]     │",
            Style::default().fg(Color::Red),
        )));

        lines.push(Line::from(Span::styled(
            "└──────────────┘  └────────────────────────────────────────────┘",
            Style::default().fg(Color::DarkGray),
        )));

        // Right: Form fields
        lines.push(Line::from(""));
        lines.push(Line::from(Span::styled(
            format!("ID:         {}", self.editing_id),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("Name:       {}", self.editing_name),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("URL:        {}", self.editing_url),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("Key:        {}***", &self.editing_key[..self.editing_key.len().min(3)]),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("Proto:      {}", PROTO_OPTIONS[self.editing_proto]),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("Enabled:    {}", if self.editing_enabled { "☑" } else { "☐" }),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("DefModel:   {}", self.editing_def_model),
            Style::default().fg(Color::White),
        )));

        lines.push(Line::from(""));
        lines.push(Line::from(Span::styled(
            "[Save]  [Close]  Tab switch panels · Esc close",
            Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
        )));

        lines
    }
}

// ── Settings Screen (12.4.3) ─────────────────────────────────────────

/// Setting section.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SettingsSection {
    Agent,
    Tools,
    UI,
    SubAgent,
    Retry,
    AgentRoles,
}

impl SettingsSection {
    pub fn all() -> &'static [SettingsSection] {
        &[
            Self::Agent,
            Self::Tools,
            Self::UI,
            Self::SubAgent,
            Self::Retry,
            Self::AgentRoles,
        ]
    }

    pub fn label(&self) -> &'static str {
        match self {
            Self::Agent => "Agent",
            Self::Tools => "Tools",
            Self::UI => "UI",
            Self::SubAgent => "SubAgent",
            Self::Retry => "Retry",
            Self::AgentRoles => "Agent Roles",
        }
    }
}

/// State of the settings screen.
#[derive(Debug)]
pub struct SettingsScreen {
    pub sections: Vec<SettingsSection>,
    pub selected_section: SettingsSection,
    pub dirty: bool,
    // Agent settings
    pub max_context_tokens: u64,
    pub max_turns: usize,
    pub auto_compress: bool,
    // More fields would be added based on actual Settings struct
}

impl SettingsScreen {
    pub fn new() -> Self {
        Self {
            sections: SettingsSection::all().to_vec(),
            selected_section: SettingsSection::Agent,
            dirty: false,
            max_context_tokens: 128000,
            max_turns: 50,
            auto_compress: true,
        }
    }

    /// Navigate to next section.
    pub fn next_section(&mut self) {
        let idx = self.sections.iter().position(|&s| s == self.selected_section).unwrap_or(0);
        self.selected_section = self.sections[(idx + 1) % self.sections.len()];
    }

    /// Navigate to previous section.
    pub fn prev_section(&mut self) {
        let idx = self.sections.iter().position(|&s| s == self.selected_section).unwrap_or(0);
        let len = self.sections.len();
        self.selected_section = self.sections[(idx + len - 1) % len];
    }

    /// Render the screen.
    pub fn render(&self, _area: Rect) -> Vec<Line<'_>> {
        let mut lines = Vec::new();

        // Title
        lines.push(Line::from(Span::styled(
            "Settings".to_string(),
            Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
        )));
        lines.push(Line::from(""));

        // Left navigation
        lines.push(Line::from(Span::styled(
            "┌──────────────┐  ┌────────────────────────────────────────────┐",
            Style::default().fg(Color::DarkGray),
        )));

        for (i, section) in self.sections.iter().enumerate() {
            let marker = if *section == self.selected_section { "> " } else { "  " };
            let style = if *section == self.selected_section {
                Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD)
            } else {
                Style::default().fg(Color::White)
            };
            lines.push(Line::from(Span::styled(
                format!("│ {}{:<14}│", marker, section.label()),
                style,
            )));
        }

        lines.push(Line::from(Span::styled(
            "└──────────────┘  └────────────────────────────────────────────┘",
            Style::default().fg(Color::DarkGray),
        )));

        // Right: Form content based on selected section
        lines.push(Line::from(""));
        match self.selected_section {
            SettingsSection::Agent => {
                lines.push(Line::from(Span::styled("Agent", Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD))));
                lines.push(Line::from(Span::styled(
                    format!("Max Context Tokens:  {}", self.max_context_tokens),
                    Style::default().fg(Color::White),
                )));
                lines.push(Line::from(Span::styled(
                    format!("Max Turns:           {}", self.max_turns),
                    Style::default().fg(Color::White),
                )));
                lines.push(Line::from(Span::styled(
                    format!("Auto Compress:       {}", if self.auto_compress { "☑" } else { "☐" }),
                    Style::default().fg(Color::White),
                )));
            }
            _ => {
                lines.push(Line::from(Span::styled(
                    format!("{} settings...", self.selected_section.label()),
                    Style::default().fg(Color::DarkGray),
                )));
            }
        }

        lines.push(Line::from(""));
        lines.push(Line::from(Span::styled(
            "[Save]  [Reset]  [Close]  ↑↓ navigate · Enter edit",
            Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
        )));

        lines
    }
}

// ── Stats Screen (12.4.4) ────────────────────────────────────────────

/// Layer statistics.
#[derive(Debug, Clone)]
pub struct LayerStats {
    pub name: String,
    pub tokens: u64,
    pub items: usize,
}

/// File context entry.
#[derive(Debug, Clone)]
pub struct FileContextEntry {
    pub path: String,
    pub tokens: u64,
}

/// Message summary.
#[derive(Debug, Clone)]
pub struct MessageSummary {
    pub r#type: String,
    pub count: usize,
}

/// State of the stats screen.
#[derive(Debug)]
pub struct StatsScreen {
    pub model_name: String,
    pub status: String,
    pub current_tokens: u64,
    pub max_tokens: u64,
    pub layers: Vec<LayerStats>,
    pub files: Vec<FileContextEntry>,
    pub messages: Vec<MessageSummary>,
}

impl StatsScreen {
    pub fn new() -> Self {
        Self {
            model_name: String::new(),
            status: "OK".to_string(),
            current_tokens: 0,
            max_tokens: 100000,
            layers: Vec::new(),
            files: Vec::new(),
            messages: Vec::new(),
        }
    }

    /// Calculate usage percentage.
    pub fn usage_percent(&self) -> f64 {
        if self.max_tokens == 0 {
            0.0
        } else {
            (self.current_tokens as f64 / self.max_tokens as f64) * 100.0
        }
    }

    /// Refresh stats (async in real implementation).
    pub fn refresh(&mut self) {
        // Would fetch fresh data from context/stats in real implementation
    }

    /// Render the screen.
    pub fn render(&self, _area: Rect) -> Vec<Line<'_>> {
        let mut lines = Vec::new();
        let pct = self.usage_percent();

        // Title
        lines.push(Line::from(Span::styled(
            "Context Statistics".to_string(),
            Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
        )));
        lines.push(Line::from(""));

        // Basic stats
        lines.push(Line::from(Span::styled(
            format!("Model:  {}", self.model_name),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            format!("Status: {}", self.status),
            Style::default().fg(if self.status == "OK" { Color::Green } else { Color::Yellow }),
        )));
        lines.push(Line::from(Span::styled(
            format!("Tokens: {:,} / {:,} ({:.1}%)", self.current_tokens, self.max_tokens, pct),
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(""));

        // Progress bar
        let bar_width = 40;
        let filled = ((pct / 100.0) * bar_width as f64) as usize;
        let bar_color = if pct < 70.0 {
            Color::Green
        } else if pct < 90.0 {
            Color::Yellow
        } else {
            Color::Red
        };
        let bar = format!(
            "[{}{}] {:.1}% used",
            "█".repeat(filled),
            "░".repeat(bar_width - filled),
            pct
        );
        lines.push(Line::from(Span::styled(bar, Style::default().fg(bar_color))));
        lines.push(Line::from(""));

        // Layer details header
        lines.push(Line::from(Span::styled(
            "Layer Details",
            Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
        )));
        lines.push(Line::from(Span::styled(
            "┌──────────┬────────────┬───────┬──────────┐",
            Style::default().fg(Color::DarkGray),
        )));
        lines.push(Line::from(Span::styled(
            "│ Layer    │ Tokens     │ Items │ % Total  │",
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            "├──────────┼────────────┼───────┼──────────┤",
            Style::default().fg(Color::DarkGray),
        )));

        for layer in &self.layers {
            let layer_pct = if self.current_tokens == 0 {
                0.0
            } else {
                (layer.tokens as f64 / self.current_tokens as f64) * 100.0
            };
            let color = if layer_pct > 50.0 { Color::Red } else { Color::White };
            lines.push(Line::from(Span::styled(
                format!("│ {:<8} │ {:>10,} │ {:>5} │ {:>7.1}% │", layer.name, layer.tokens, layer.items, layer_pct),
                Style::default().fg(color),
            )));
        }

        lines.push(Line::from(Span::styled(
            "└──────────┴────────────┴───────┴──────────┘",
            Style::default().fg(Color::DarkGray),
        )));
        lines.push(Line::from(""));

        // Budget allocation
        lines.push(Line::from(Span::styled(
            "Budget Allocation",
            Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
        )));
        lines.push(Line::from(Span::styled(
            "• System: Priority (always included)",
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            "• Project Docs: Included with System",
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            "• Project Files: Up to 40% of remaining",
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(Span::styled(
            "• Conversation: Up to 60% of remaining",
            Style::default().fg(Color::White),
        )));
        lines.push(Line::from(""));

        // Footer
        lines.push(Line::from(Span::styled(
            "[Refresh (r)]  [Close (Esc/q)]",
            Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
        )));

        lines
    }
}
