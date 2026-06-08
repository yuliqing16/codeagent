//! TUI module for CodeFlow — fully aligned with the Python Textual TUI experience.
//!
//! Key features matching the Python codeflow TUI:
//! - Streaming responses (non-blocking, background agent task via tokio channels)
//! - Three input modes: prompt (>), command (/), shell (!) with visual prefix
//! - Command completion dropdown (arrow/tab/enter navigation)
//! - Tabbed sidebar: Overview, Files, Activity, Skills (mouse-clickable)
//! - Status bar: context usage bar, progress animation, verification status
//! - Tool call groups: collapsible, click-to-expand
//! - Esc to cancel running operations
//! - Shift+Tab to toggle Build/Plan collaboration mode
//! - Mouse support for tab switching and tool call expand/collapse
//! - Narrow-screen responsive: sidebar hides when width < 80
//! - Modal screens: Model Select, Endpoint Manager, Settings, Stats
//! - Decision selector widget for Plan mode decisions
//! - SubAgent cards for background agent tracking

mod app;
mod chat;
mod completion;
mod decision;
mod input;
mod screens;
mod sidebar;
mod status_bar;
mod subagent;

pub use app::run_tui;
pub use chat::ChatState;
pub use decision::DecisionSelectorWidget;
pub use screens::{ModelSelectScreen, EndpointManagerScreen, SettingsScreen, StatsScreen};
pub use subagent::SubAgentWidget;
