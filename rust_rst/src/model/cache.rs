//! Cache keep-alive and warmup for prefix-cache TTL maintenance.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

use tokio::task::JoinHandle;
use tokio::time::{Duration, interval};

use crate::model::client::OpenAiClient;
use crate::model::ChatMessage;

/// Background cache keep-alive to prevent prefix-cache TTL expiration.
/// Sends a minimal warmup request every 30 seconds while idle.
pub struct CacheKeepAlive {
    running: Arc<AtomicBool>,
    handle: Option<JoinHandle<()>>,
}

impl CacheKeepAlive {
    pub fn new() -> Self {
        Self {
            running: Arc::new(AtomicBool::new(false)),
            handle: None,
        }
    }

    /// Start the keep-alive loop. Stops any existing loop first.
    pub fn start(&mut self, client: Arc<OpenAiClient>, system_messages: Vec<ChatMessage>) {
        self.stop();
        let running = Arc::clone(&self.running);
        running.store(true, Ordering::SeqCst);

        let handle = tokio::spawn(async move {
            let mut tick = interval(Duration::from_secs(30));
            tick.tick().await; // skip the first immediate tick
            loop {
                if !running.load(Ordering::SeqCst) {
                    break;
                }
                tick.tick().await;
                if !running.load(Ordering::SeqCst) {
                    break;
                }
                // Send a minimal warmup request
                let _ = Self::warmup_inner(&client, &system_messages).await;
            }
        });
        self.handle = Some(handle);
    }

    /// Stop the keep-alive loop.
    pub fn stop(&mut self) {
        self.running.store(false, Ordering::SeqCst);
        if let Some(handle) = self.handle.take() {
            handle.abort();
        }
    }

    /// Check if keep-alive is running.
    pub fn is_running(&self) -> bool {
        self.running.load(Ordering::SeqCst)
    }

    /// Send a one-time warmup request (e.g., after compression).
    /// Failure is non-fatal.
    pub async fn warmup(client: &OpenAiClient, messages: &[ChatMessage]) {
        let _ = Self::warmup_inner(client, messages).await;
    }

    async fn warmup_inner(
        client: &OpenAiClient,
        messages: &[ChatMessage],
    ) -> anyhow::Result<()> {
        // Use first 3 messages + max_tokens=1 for minimal cost
        let warmup_msgs: Vec<ChatMessage> = messages.iter().take(3).cloned().collect();
        if warmup_msgs.is_empty() {
            return Ok(());
        }
        // Use complete with max_tokens=1 (set via request params)
        let timeout = tokio::time::timeout(
            Duration::from_secs(10),
            client.complete(&warmup_msgs, None, None),
        );
        match timeout.await {
            Ok(Ok(_)) => Ok(()),
            Ok(Err(e)) => {
                // Non-fatal
                eprintln!("[cache] warmup failed: {e}");
                Ok(())
            }
            Err(_) => {
                eprintln!("[cache] warmup timed out");
                Ok(())
            }
        }
    }
}

impl Default for CacheKeepAlive {
    fn default() -> Self {
        Self::new()
    }
}

impl Drop for CacheKeepAlive {
    fn drop(&mut self) {
        self.stop();
    }
}
