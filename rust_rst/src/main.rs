use anyhow::Result;
use clap::Parser;

use codeflow_rst::config::load_settings;
use codeflow_rst::{commands, VERSION};

#[derive(Debug, Parser)]
#[command(name = "codeflow-rst", version = VERSION, about = "CodeFlow - Terminal AI Agent")]
struct Cli {
    #[arg(short, long, help = "Enable debug logging to debug.txt")]
    debug: bool,

    #[arg(short, long, help = "Run in headless mode with the given message")]
    message: Option<String>,

    #[arg(short = 'c', long, help = "Continue the last conversation in the current directory")]
    continue_last: bool,

    #[arg(short = 't', long, help = "Run in interactive headless REPL mode")]
    tty: bool,
}

#[tokio::main]
async fn main() -> Result<()> {
    let cli = Cli::parse();
    let settings = load_settings(None)?;

    if cli.debug {
        eprintln!("Debug logging enabled: debug.txt");
    }

    if cli.tty {
        commands::run_repl(settings).await
    } else if let Some(message) = cli.message {
        let result = codeflow_rst::runtime::run_headless_result(settings, &message).await?;
        if !result.content.is_empty() {
            println!("{}", result.content);
        }
        if !result.error.is_empty() {
            eprintln!("{}", result.error);
        }
        std::process::exit(result.exit_code);
    } else {
        codeflow_rst::tui::run_tui(settings, cli.continue_last).await
    }
}
