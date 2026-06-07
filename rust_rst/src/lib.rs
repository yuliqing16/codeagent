pub mod agent;
pub mod commands;
pub mod config;
pub mod model;
pub mod project_context;
pub mod runtime;
pub mod tools;
pub mod tui;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
