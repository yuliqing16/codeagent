//! Decision Selector Widget - Plan mode decision cards with keyboard navigation.
//! 
//! Implements spec 12.3.3: DecisionSelectorWidget for Plan mode decision blocks.

use ratatui::text::{Line, Span};
use ratatui::style::{Color, Modifier, Style};

/// A single decision option.
#[derive(Debug, Clone)]
pub struct DecisionOption {
    pub label: String,
    pub description: Option<String>,
    pub value: String,
}

/// State of the decision selector widget.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DecisionState {
    /// Not yet activated (just rendered as static content).
    Inactive,
    /// User is navigating options.
    Selecting {
        selected_index: usize,
        multiple: bool,
        selected_indices: Vec<usize>,
    },
    /// User selected "Other..." and is typing custom input.
    CustomInput(String),
}

/// Decision selector widget for Plan mode decisions.
#[derive(Debug, Clone)]
pub struct DecisionSelectorWidget {
    pub title: String,
    pub question: String,
    pub options: Vec<DecisionOption>,
    pub multiple: bool,
    pub state: DecisionState,
}

impl DecisionSelectorWidget {
    pub fn new(title: String, question: String, options: Vec<DecisionOption>, multiple: bool) -> Self {
        Self {
            title,
            question,
            options,
            multiple,
            state: DecisionState::Inactive,
        }
    }

    /// Activate the widget for selection.
    pub fn activate(&mut self) {
        if matches!(self.state, DecisionState::Inactive) {
            self.state = DecisionState::Selecting {
                selected_index: 0,
                multiple: self.multiple,
                selected_indices: Vec::new(),
            };
        }
    }

    /// Deactivate the widget.
    pub fn deactivate(&mut self) {
        self.state = DecisionState::Inactive;
    }

    /// Navigate up.
    pub fn navigate_up(&mut self) {
        if let DecisionState::Selecting { selected_index, .. } = &mut self.state {
            if *selected_index > 0 {
                *selected_index -= 1;
            } else if !self.options.is_empty() {
                *selected_index = self.options.len() - 1;
            }
        }
    }

    /// Navigate down.
    pub fn navigate_down(&mut self) {
        if let DecisionState::Selecting { selected_index, .. } = &mut self.state {
            if *selected_index < self.options.len().saturating_sub(1) {
                *selected_index += 1;
            } else {
                *selected_index = 0;
            }
        }
    }

    /// Toggle selection (for multiple mode).
    pub fn toggle_selection(&mut self) {
        if let DecisionState::Selecting { selected_index, selected_indices, .. } = &mut self.state {
            let idx = *selected_index;
            if selected_indices.contains(&idx) {
                selected_indices.retain(|&i| i != idx);
            } else {
                selected_indices.push(idx);
            }
        }
    }

    /// Confirm selection. Returns the selected value(s).
    pub fn confirm(&mut self) -> Option<Vec<String>> {
        match &self.state {
            DecisionState::Selecting { selected_index, selected_indices, .. } => {
                if self.multiple && !selected_indices.is_empty() {
                    let values: Vec<String> = selected_indices
                        .iter()
                        .filter_map(|&i| self.options.get(i).map(|o| o.value.clone()))
                        .collect();
                    self.deactivate();
                    Some(values)
                } else if !self.options.is_empty() {
                    let value = self.options[*selected_index].value.clone();
                    self.deactivate();
                    Some(vec![value])
                } else {
                    None
                }
            }
            DecisionState::CustomInput(input) => {
                let value = input.clone();
                self.deactivate();
                Some(vec![value])
            }
            DecisionState::Inactive => None,
        }
    }

    /// Handle numeric key press (1-9) for direct selection.
    pub fn handle_number(&mut self, digit: u8) -> Option<Vec<String>> {
        if let DecisionState::Selecting { selected_index, .. } = &mut self.state {
            let idx = (digit - 1) as usize;
            if idx < self.options.len() {
                *selected_index = idx;
                return self.confirm();
            }
        }
        None
    }

    /// Check if an option is "Other..." and activate custom input mode.
    pub fn try_enter_custom_input(&mut self) -> bool {
        if let DecisionState::Selecting { selected_index, .. } = &self.state {
            if let Some(option) = self.options.get(*selected_index) {
                if option.label.to_lowercase().contains("other") {
                    self.state = DecisionState::CustomInput(String::new());
                    return true;
                }
            }
        }
        false
    }

    /// Add character to custom input.
    pub fn add_custom_input_char(&mut self, c: char) {
        if let DecisionState::CustomInput(input) = &mut self.state {
            input.push(c);
        }
    }

    /// Remove last character from custom input.
    pub fn remove_custom_input_char(&mut self) {
        if let DecisionState::CustomInput(input) = &mut self.state {
            input.pop();
        }
    }

    /// Confirm custom input.
    pub fn confirm_custom_input(&mut self) -> Option<Vec<String>> {
        if let DecisionState::CustomInput(input) = &self.state {
            let value = input.clone();
            self.deactivate();
            Some(vec![value])
        } else {
            None
        }
    }

    /// Render the widget as lines.
    pub fn render(&self) -> Vec<Line<'_>> {
        let mut lines = Vec::new();

        // Title border
        lines.push(Line::from(Span::styled(
            format!("┌─ {} ─", self.title),
            Style::default().fg(Color::Cyan).add_modifier(Modifier::BOLD),
        )));

        // Question
        lines.push(Line::from(Span::styled(
            format!("│ {}", self.question),
            Style::default().fg(Color::White),
        )));

        // Options
        match &self.state {
            DecisionState::Inactive => {
                for (i, option) in self.options.iter().enumerate() {
                    let icon = if self.multiple { "□" } else { "○" };
                    let num = i + 1;
                    lines.push(Line::from(vec![
                        Span::styled(
                            format!("│ {num}. {icon} "),
                            Style::default().fg(Color::DarkGray),
                        ),
                        Span::styled(
                            option.label.clone(),
                            Style::default().fg(Color::White),
                        ),
                    ]));
                    if let Some(desc) = &option.description {
                        lines.push(Line::from(Span::styled(
                            format!("│      {desc}"),
                            Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
                        )));
                    }
                }
            }
            DecisionState::Selecting { selected_index, selected_indices, .. } => {
                for (i, option) in self.options.iter().enumerate() {
                    let is_selected = *selected_index == i;
                    let is_checked = selected_indices.contains(&i);
                    
                    let icon = if self.multiple {
                        if is_checked { "▣" } else { "□" }
                    } else {
                        if is_selected { "●" } else { "○" }
                    };

                    let num = i + 1;
                    let style = if is_selected {
                        Style::default()
                            .bg(Color::Rgb(31, 48, 80))
                            .fg(Color::White)
                            .add_modifier(Modifier::BOLD)
                    } else {
                        Style::default().fg(Color::White)
                    };

                    lines.push(Line::from(vec![
                        Span::styled(
                            format!("│ {num}. {icon} "),
                            style,
                        ),
                        Span::styled(
                            option.label.clone(),
                            style,
                        ),
                    ]));

                    if let Some(desc) = &option.description {
                        let desc_style = if is_selected {
                            style
                        } else {
                            Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC)
                        };
                        lines.push(Line::from(Span::styled(
                            format!("│      {desc}"),
                            desc_style,
                        )));
                    }
                }

                // Help text
                lines.push(Line::from(Span::styled(
                    "│ ↑↓ navigate · Enter confirm · Space toggle · Esc cancel",
                    Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
                )));
            }
            DecisionState::CustomInput(input) => {
                lines.push(Line::from(vec![
                    Span::styled("│ Custom: ", Style::default().fg(Color::Yellow)),
                    Span::styled(input.clone(), Style::default().fg(Color::White)),
                ]));
                lines.push(Line::from(Span::styled(
                    "│ Type and press Enter to submit",
                    Style::default().fg(Color::DarkGray).add_modifier(Modifier::ITALIC),
                )));
            }
        }

        // Bottom border
        lines.push(Line::from(Span::styled(
            "└─────",
            Style::default().fg(Color::Cyan),
        )));

        lines
    }
}
