//! Input state with three modes (prompt/command/shell), history, and completion.

use crate::input_history::InputHistory;

/// Input mode types, matching the Python TUI.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum InputMode {
    Prompt,   // > Default: send to AI
    Command,  // / Slash command
    Shell,    // ! Shell command
}

impl InputMode {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Prompt => "prompt",
            Self::Command => "command",
            Self::Shell => "shell",
        }
    }

    /// The visual prefix character shown in the input row.
    pub fn prefix(&self) -> &'static str {
        match self {
            Self::Prompt => ">",
            Self::Command => "/",
            Self::Shell => "!",
        }
    }

    /// Capitalized label for mode hint.
    pub fn label(&self) -> &'static str {
        match self {
            Self::Prompt => "Prompt",
            Self::Command => "Command",
            Self::Shell => "Shell",
        }
    }
}

/// Manages input state with cursor, mode, history, and submission.
///
/// The cursor is stored as a **character index** (not byte offset) so that
/// UTF-8 multi-byte characters (e.g. CJK) are handled correctly.
#[derive(Debug)]
pub struct InputState {
    content: String,
    /// Cursor position in **characters** (not bytes).
    cursor_char: usize,
    mode: InputMode,
    history: InputHistory,
    submitted: Option<SubmittedInput>,
    /// Draft saved when navigating history, restored on navigating back.
    draft: String,
}

/// What was submitted when the user pressed Enter.
#[derive(Debug, Clone)]
pub struct SubmittedInput {
    pub text: String,
    pub mode: InputMode,
}

impl InputState {
    pub fn new() -> Self {
        Self {
            content: String::new(),
            cursor_char: 0,
            mode: InputMode::Prompt,
            history: InputHistory::new(200),
            submitted: None,
            draft: String::new(),
        }
    }

    pub fn content(&self) -> &str {
        &self.content
    }

    /// Return the cursor offset in **bytes** for rendering.
    pub fn cursor_offset(&self) -> usize {
        self.content
            .char_indices()
            .nth(self.cursor_char)
            .map_or(self.content.len(), |(i, _)| i)
    }

    /// Total number of characters in the content.
    fn char_count(&self) -> usize {
        self.content.chars().count()
    }

    /// Convert a character index to a byte index.
    fn char_to_byte(&self, char_idx: usize) -> usize {
        self.content
            .char_indices()
            .nth(char_idx)
            .map_or(self.content.len(), |(i, _)| i)
    }

    pub fn mode(&self) -> InputMode {
        self.mode
    }

    /// Set mode explicitly.
    pub fn set_mode(&mut self, mode: InputMode) {
        if self.mode != mode {
            self.mode = mode;
            // Reset history navigation when mode changes
            self.history.reset_index();
        }
    }

    /// Insert a character at cursor position.
    pub fn insert_char(&mut self, c: char) {
        let byte_idx = self.char_to_byte(self.cursor_char);
        self.content.insert(byte_idx, c);
        self.cursor_char += 1;
    }

    /// Delete character before cursor.
    pub fn backspace(&mut self) {
        if self.cursor_char > 0 {
            self.cursor_char -= 1;
            let byte_idx = self.char_to_byte(self.cursor_char);
            self.content.remove(byte_idx);
        }
    }

    /// Delete character at cursor.
    pub fn delete(&mut self) {
        if self.cursor_char < self.char_count() {
            let byte_idx = self.char_to_byte(self.cursor_char);
            self.content.remove(byte_idx);
        }
    }

    /// Move cursor left by one character.
    pub fn move_left(&mut self) {
        if self.cursor_char > 0 {
            self.cursor_char -= 1;
        }
    }

    /// Move cursor right by one character.
    pub fn move_right(&mut self) {
        if self.cursor_char < self.char_count() {
            self.cursor_char += 1;
        }
    }

    /// Move cursor to start.
    pub fn move_home(&mut self) {
        self.cursor_char = 0;
    }

    /// Move cursor to end.
    pub fn move_end(&mut self) {
        self.cursor_char = self.char_count();
    }

    /// Submit the current input.
    pub fn submit(&mut self) {
        let trimmed = self.content.trim().to_string();
        if trimmed.is_empty() {
            return;
        }

        // Record in history
        self.history.add(&trimmed);

        self.submitted = Some(SubmittedInput {
            text: trimmed,
            mode: self.mode,
        });

        // Clear input
        self.content.clear();
        self.cursor_char = 0;
        self.mode = InputMode::Prompt; // Reset mode after submit
        self.draft.clear();
    }

    /// Take the submitted input (if any).
    pub fn take_submitted(&mut self) -> Option<SubmittedInput> {
        self.submitted.take()
    }

    /// Handle history up (older entries).
    pub fn history_up(&mut self) {
        if self.history.entries().is_empty() {
            return;
        }
        // Save draft on first navigation
        if self.draft.is_empty() && !self.content.is_empty() {
            self.draft = self.content.clone();
        }
        if let Some(entry) = self.history.prev() {
            self.content = entry.to_string();
            self.cursor_char = self.char_count();
        }
    }

    /// Handle history down (newer entries).
    pub fn history_down(&mut self) {
        if let Some(entry) = self.history.next() {
            self.content = entry.to_string();
            self.cursor_char = self.char_count();
        } else {
            // Restore draft
            self.content = self.draft.clone();
            self.cursor_char = self.char_count();
        }
    }

    /// Clear the input and reset to prompt mode.
    pub fn clear(&mut self) {
        self.content.clear();
        self.cursor_char = 0;
        self.mode = InputMode::Prompt;
    }

    /// Handle a typed character that may be a mode switch prefix.
    /// Returns true if the character was consumed as a mode switch.
    pub fn try_mode_switch(&mut self, c: char) -> bool {
        if !self.content.is_empty() {
            return false;
        }
        match c {
            '/' => {
                self.set_mode(InputMode::Command);
                true
            }
            '!' => {
                self.set_mode(InputMode::Shell);
                true
            }
            _ => false,
        }
    }

    /// On backspace when content is empty, revert to prompt mode.
    pub fn backspace_mode_revert(&mut self) -> bool {
        if self.content.is_empty() && self.mode != InputMode::Prompt {
            self.mode = InputMode::Prompt;
            true
        } else {
            false
        }
    }
}
