//! Retry logic with exponential backoff for API calls.

use std::time::Duration;

use anyhow::Result;
use tokio::time::sleep;

use crate::config::RetrySettings;

/// Parse a `Retry-After` header value into a Duration.
/// Supports both seconds (e.g. "30") and HTTP-date format.
pub fn parse_retry_after(header_value: &str) -> Option<Duration> {
    let trimmed = header_value.trim();
    // Try seconds first
    if let Ok(seconds) = trimmed.parse::<u64>() {
        return Some(Duration::from_secs(seconds));
    }
    // Try HTTP-date (e.g. "Fri, 31 Dec 2024 23:59:59 GMT")
    // For simplicity, we just parse relative seconds; HTTP-date parsing
    // would require chrono. Return None to fall back to exponential backoff.
    None
}

/// Guard that tracks whether any content has been emitted to the caller
/// during streaming. Once `emitted` is true, no more retries should happen.
#[derive(Debug, Clone, Default)]
pub struct StreamingRetryGuard {
    emitted: bool,
}

impl StreamingRetryGuard {
    pub fn new() -> Self {
        Self { emitted: false }
    }

    /// Mark that content has been emitted to the caller.
    pub fn mark_emitted(&mut self) {
        self.emitted = true;
    }

    /// Check if any content has been emitted.
    pub fn has_emitted(&self) -> bool {
        self.emitted
    }

    /// Check if retry is allowed (only if nothing has been emitted yet).
    pub fn can_retry(&self) -> bool {
        !self.emitted
    }
}

/// Determine if an error is retryable based on the settings.
pub fn is_retryable(error: &anyhow::Error, settings: &RetrySettings) -> bool {
    let error_str = error.to_string().to_ascii_lowercase();

    if settings.retry_on_timeout && error_str.contains("timed out") {
        return true;
    }
    if settings.retry_on_429 && (error_str.contains("429") || error_str.contains("rate limit")) {
        return true;
    }
    if settings.retry_on_5xx && (error_str.contains("500") || error_str.contains("502") || error_str.contains("503") || error_str.contains("504") || error_str.contains("server error")) {
        return true;
    }
    if settings.retry_on_network && (error_str.contains("connection") || error_str.contains("network") || error_str.contains("dns")) {
        return true;
    }
    false
}

/// Calculate the wait time for a given attempt with exponential backoff and jitter.
pub fn backoff_duration(attempt: u64, settings: &RetrySettings) -> Duration {
    use rand::Rng;
    let base_wait = settings.initial_wait * 2_f64.powi(attempt as i32);
    let jitter = if settings.jitter > 0.0 {
        rand::thread_rng().gen_range(0.0..settings.jitter)
    } else {
        0.0
    };
    let wait = (base_wait + jitter).min(settings.max_wait);
    Duration::from_secs_f64(wait)
}

/// Execute an async operation with retry logic.
pub async fn with_retry<F, Fut, T>(
    settings: &RetrySettings,
    operation: F,
) -> Result<T>
where
    F: Fn() -> Fut,
    Fut: std::future::Future<Output = Result<T>>,
{
    let mut last_error = None;
    for attempt in 0..settings.max_attempts {
        match operation().await {
            Ok(result) => return Ok(result),
            Err(error) => {
                let is_last = attempt + 1 >= settings.max_attempts;
                if is_last || !is_retryable(&error, settings) {
                    return Err(error);
                }
                let duration = backoff_duration(attempt, settings);
                sleep(duration).await;
                last_error = Some(error);
            }
        }
    }
    Err(last_error.unwrap_or_else(|| anyhow::anyhow!("Retry failed")))
}
