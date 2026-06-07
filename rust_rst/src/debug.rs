//! Debug logging utilities.

use std::fs::OpenOptions;
use std::io::Write as IoWrite;
use std::sync::Mutex;

/// A simple debug logger that writes to a file.
pub struct DebugLog {
    enabled: bool,
    file: Option<Mutex<std::fs::File>>,
}

impl DebugLog {
    /// Create a new debug log. If `path` is None, logging is disabled.
    pub fn new(path: Option<&std::path::Path>) -> Self {
        let file = path.and_then(|p| {
            OpenOptions::new()
                .create(true)
                .append(true)
                .open(p)
                .ok()
        });
        Self {
            enabled: file.is_some(),
            file: file.map(Mutex::new),
        }
    }

    /// Log a message.
    pub fn log(&self, message: &str) {
        if !self.enabled {
            return;
        }
        if let Some(file) = &self.file {
            if let Ok(mut f) = file.lock() {
                let timestamp = chrono::Local::now().to_rfc3339_opts(chrono::SecondsFormat::Millis, false);
                let _ = writeln!(f, "[{timestamp}] {message}");
            }
        }
    }

    /// Log an error.
    pub fn log_error(&self, error: impl std::fmt::Display, context: &str) {
        self.log(&format!("ERROR: {context}: {error}"));
    }
}

/// Global debug log instance.
static DEBUG_LOG: std::sync::OnceLock<DebugLog> = std::sync::OnceLock::new();

/// Initialize the global debug log.
pub fn init_debug_log(path: Option<&std::path::Path>) {
    let _ = DEBUG_LOG.set(DebugLog::new(path));
}

/// Get the global debug log.
pub fn debug_log() -> &'static DebugLog {
    DEBUG_LOG.get_or_init(|| DebugLog::new(None::<&std::path::Path>))
}
