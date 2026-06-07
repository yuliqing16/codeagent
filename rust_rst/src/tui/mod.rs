use anyhow::Result;

use crate::config::Settings;
use crate::runtime::build_runtime_with_continue;

pub async fn run_tui(settings: Settings, continue_last: bool) -> Result<()> {
    let runtime = build_runtime_with_continue(settings, std::env::current_dir()?, continue_last)?;
    let model = if runtime.model_client.current_model.is_empty() {
        "not set"
    } else {
        runtime.model_client.current_model.as_str()
    };
    println!("CodeFlow Rust TUI migration scaffold");
    println!("Model: {model}");
    println!("Continue last: {continue_last}");
    println!("Restored messages: {}", runtime.agent.messages().len());
    println!("Full ratatui UI migration is in progress.");
    Ok(())
}
