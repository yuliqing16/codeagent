//! Command completion dropdown.

use ratatui::text::{Line, Span};
use ratatui::style::{Color, Modifier, Style};

use crate::commands::CommandRegistry;

/// A selectable completion item.
#[derive(Debug, Clone)]
pub struct CompletionItem {
    pub value: String,
    pub label: String,
    pub description: String,
    pub category: String,
}

/// Manages the command completion dropdown state.
#[derive(Debug)]
pub struct CompletionState {
    items: Vec<CompletionItem>,
    selected_index: usize,
    visible: bool,
    filter: String,
}

impl CompletionState {
    pub fn new() -> Self {
        Self {
            items: Vec::new(),
            selected_index: 0,
            visible: false,
            filter: String::new(),
        }
    }

    /// Show completion items for the given prefix, using the command registry.
    pub fn show_commands(&mut self, registry: &CommandRegistry, prefix: &str) {
        self.filter = prefix.to_ascii_lowercase();
        let specs = if self.filter.is_empty() {
            registry.format_command_list(None);
            // Get all commands sorted
            let mut all: Vec<_> = registry
                .commands()
                .values()
                .map(|c| c.spec())
                .collect();
            all.sort_by(|a, b| a.category.cmp(&b.category).then_with(|| a.name.cmp(&b.name)));
            all
        } else {
            registry.fuzzy_match(&self.filter)
        };

        self.items = specs
            .into_iter()
            .map(|spec| CompletionItem {
                value: spec.name.clone(),
                label: format!("/{}", spec.name),
                description: spec.description.clone(),
                category: spec.category.clone(),
            })
            .collect();

        self.selected_index = 0;
        self.visible = !self.items.is_empty();
    }

    /// Hide the completion dropdown.
    pub fn hide(&mut self) {
        self.visible = false;
        self.items.clear();
        self.selected_index = 0;
    }

    pub fn is_visible(&self) -> bool {
        self.visible
    }

    /// Move selection down.
    pub fn select_next(&mut self) {
        if !self.items.is_empty() && self.visible {
            self.selected_index = (self.selected_index + 1) % self.items.len();
        }
    }

    /// Move selection up.
    pub fn select_prev(&mut self) {
        if !self.items.is_empty() && self.visible {
            self.selected_index = (self.selected_index + self.items.len() - 1) % self.items.len();
        }
    }

    /// Get the currently selected completion value.
    pub fn get_selected(&self) -> Option<&str> {
        if self.visible && !self.items.is_empty() {
            Some(&self.items[self.selected_index].value)
        } else {
            None
        }
    }

    /// Maximum number of visible completion items.
    pub fn max_visible(&self) -> usize {
        8
    }

    /// Render the completion dropdown as Lines.
    pub fn render(&self) -> Vec<Line<'_>> {
        if !self.visible || self.items.is_empty() {
            return Vec::new();
        }

        let start = if self.selected_index >= self.max_visible() {
            self.selected_index - self.max_visible() + 1
        } else {
            0
        };
        let end = (start + self.max_visible()).min(self.items.len());

        let mut lines = Vec::new();
        for i in start..end {
            let item = &self.items[i];
            let is_selected = i == self.selected_index;

            let name_style = if is_selected {
                Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD | Modifier::REVERSED)
            } else {
                Style::default().fg(Color::Cyan)
            };
            let desc_style = if is_selected {
                Style::default().fg(Color::White)
            } else {
                Style::default().fg(Color::DarkGray)
            };
            let cat_style = if is_selected {
                Style::default().fg(Color::White).add_modifier(Modifier::REVERSED)
            } else {
                Style::default().fg(Color::DarkGray)
            };

            lines.push(Line::from(vec![
                Span::styled(format!("{:<9}", item.category), cat_style),
                Span::styled(item.label.clone(), name_style),
                Span::styled(format!("  {}", item.description), desc_style),
            ]));
        }
        lines
    }
}
