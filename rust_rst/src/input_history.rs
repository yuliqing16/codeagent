//! Input history management for REPL and TUI.

/// A bounded history of input strings.
#[derive(Debug, Clone)]
pub struct InputHistory {
    entries: Vec<String>,
    max_size: usize,
    current_index: usize,
}

impl InputHistory {
    pub fn new(max_size: usize) -> Self {
        Self {
            entries: Vec::new(),
            max_size,
            current_index: 0,
        }
    }

    /// Add an entry to the history. Deduplicates consecutive identical entries.
    pub fn add(&mut self, entry: impl Into<String>) {
        let entry = entry.into();
        if self.entries.last().is_some_and(|last| last == &entry) {
            return;
        }
        if self.entries.len() >= self.max_size {
            self.entries.remove(0);
        }
        self.entries.push(entry);
        self.current_index = self.entries.len();
    }

    /// Move to the previous entry (older).
    pub fn prev(&mut self) -> Option<&str> {
        if self.current_index > 0 {
            self.current_index -= 1;
            Some(&self.entries[self.current_index])
        } else {
            None
        }
    }

    /// Move to the next entry (newer).
    pub fn next(&mut self) -> Option<&str> {
        if self.current_index < self.entries.len().saturating_sub(1) {
            self.current_index += 1;
            Some(&self.entries[self.current_index])
        } else {
            self.current_index = self.entries.len();
            None
        }
    }

    /// Reset the navigation index to the end.
    pub fn reset_index(&mut self) {
        self.current_index = self.entries.len();
    }

    /// Get all entries.
    pub fn entries(&self) -> &[String] {
        &self.entries
    }

    /// Search entries matching a prefix.
    pub fn search_prefix(&self, prefix: &str) -> Vec<&str> {
        self.entries
            .iter()
            .rev()
            .filter(|entry| entry.starts_with(prefix))
            .map(|entry| entry.as_str())
            .collect()
    }
}

impl Default for InputHistory {
    fn default() -> Self {
        Self::new(100)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn input_history_adds_and_navigates() {
        let mut history = InputHistory::new(5);
        history.add("first");
        history.add("second");
        history.add("third");

        assert_eq!(history.prev(), Some("third"));
        assert_eq!(history.prev(), Some("second"));
        assert_eq!(history.next(), Some("third"));
        assert_eq!(history.next(), None);
    }

    #[test]
    fn input_history_deduplicates_consecutive() {
        let mut history = InputHistory::new(10);
        history.add("hello");
        history.add("hello");
        assert_eq!(history.entries.len(), 1);
    }

    #[test]
    fn input_history_respects_max_size() {
        let mut history = InputHistory::new(3);
        history.add("a");
        history.add("b");
        history.add("c");
        history.add("d");
        assert_eq!(history.entries.len(), 3);
        assert_eq!(history.entries[0], "b");
    }
}
