//! Session statistics tracking.

use std::sync::Mutex;

/// Statistics for the current session.
#[derive(Debug, Clone, Default)]
pub struct Stats {
    pub api_requests: u64,
    pub input_tokens: u64,
    pub output_tokens: u64,
    pub cached_input_tokens: u64,
    pub tool_calls: u64,
    pub files_read: u64,
    pub files_written: u64,
}

/// Thread-safe stats tracker.
pub struct StatsTracker {
    stats: Mutex<Stats>,
}

impl StatsTracker {
    pub fn new() -> Self {
        Self {
            stats: Mutex::new(Stats::default()),
        }
    }

    /// Record an API request.
    pub fn record_api_request(&self, input_tokens: u64, output_tokens: u64, cached_tokens: u64) {
        let mut stats = self.stats.lock().unwrap();
        stats.api_requests += 1;
        stats.input_tokens += input_tokens;
        stats.output_tokens += output_tokens;
        stats.cached_input_tokens += cached_tokens;
    }

    /// Record a tool call.
    pub fn record_tool_call(&self) {
        let mut stats = self.stats.lock().unwrap();
        stats.tool_calls += 1;
    }

    /// Record a file read.
    pub fn record_file_read(&self) {
        let mut stats = self.stats.lock().unwrap();
        stats.files_read += 1;
    }

    /// Record a file write.
    pub fn record_file_write(&self) {
        let mut stats = self.stats.lock().unwrap();
        stats.files_written += 1;
    }

    /// Get a snapshot of current stats.
    pub fn snapshot(&self) -> Stats {
        self.stats.lock().unwrap().clone()
    }
}

impl Default for StatsTracker {
    fn default() -> Self {
        Self::new()
    }
}
