//! Retry logic with exponential backoff for API calls.

use std::time::Duration;

use anyhow::Result;
use tokio::time::sleep;

use crate::config::RetrySettings;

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
