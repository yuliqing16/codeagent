use std::collections::HashSet;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

use async_trait::async_trait;
use serde_json::json;

use crate::agent::history::SharedSessionManager;
use crate::commands::{Command, CommandContext, CommandRegistry, CommandResult, CommandSpec};
use crate::config::Settings;
use crate::tools::ToolRegistry;

pub fn build_builtin_command_registry(
    settings: Settings,
    current_model: String,
    tools: ToolRegistry,
    session_manager: SharedSessionManager,
) -> CommandRegistry {
    let mut registry = CommandRegistry::new();
    registry.register(HelpCommand);
    registry.register(ClearCommand);
    registry.register(AboutCommand {
        current_model: current_model.clone(),
    });
    registry.register(ToolsCommand {
        tool_names: tools.list_names(),
    });
    registry.register(StatusCommand {
        settings,
        current_model,
    });
    registry.register(VerifyCommand {
        tools: tools.clone(),
    });
    registry.register(DiffCommand {
        tools: tools.clone(),
    });
    registry.register(FormatCommand {
        tools: tools.clone(),
    });
    registry.register(RevertCommand { tools });
    registry.register(MentionCommand {
        session_manager: session_manager.clone(),
    });
    registry.register(SessionsCommand {
        session_manager: session_manager.clone(),
    });
    registry.register(ExportCommand { session_manager });
    registry.register(QuitCommand);
    registry
}

pub struct HelpCommand;

#[async_trait]
impl Command for HelpCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("help", "Show help for available commands");
        spec.aliases = vec!["?".to_string()];
        spec.category = "Help".to_string();
        spec
    }

    async fn execute(&self, _ctx: CommandContext) -> CommandResult {
        CommandResult::success("Use /tools, /status, /about, /clear, or /quit.")
    }
}

pub struct ClearCommand;

#[async_trait]
impl Command for ClearCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("clear", "Clear conversation context");
        spec.category = "Session".to_string();
        spec
    }

    async fn execute(&self, _ctx: CommandContext) -> CommandResult {
        CommandResult::success("Context cleared")
    }
}

pub struct AboutCommand {
    current_model: String,
}

#[async_trait]
impl Command for AboutCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("about", "Show system information");
        spec.category = "Help".to_string();
        spec
    }

    async fn execute(&self, _ctx: CommandContext) -> CommandResult {
        CommandResult::success(format!(
            "CodeFlow Rust v{}\nPlatform: {}\nModel: {}",
            crate::VERSION,
            std::env::consts::OS,
            if self.current_model.is_empty() {
                "Not selected"
            } else {
                self.current_model.as_str()
            }
        ))
    }
}

pub struct ToolsCommand {
    tool_names: Vec<String>,
}

#[async_trait]
impl Command for ToolsCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("tools", "List available tools");
        spec.category = "Debug".to_string();
        spec
    }

    async fn execute(&self, _ctx: CommandContext) -> CommandResult {
        if self.tool_names.is_empty() {
            return CommandResult::success("No tools available");
        }
        let mut lines = vec!["Available tools:".to_string()];
        for name in &self.tool_names {
            lines.push(format!("  - {name}"));
        }
        CommandResult::success(lines.join("\n"))
    }
}

pub struct StatusCommand {
    settings: Settings,
    current_model: String,
}

#[async_trait]
impl Command for StatusCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("status", "Show model, context, verification, and task status");
        spec.category = "Context".to_string();
        spec
    }

    async fn execute(&self, _ctx: CommandContext) -> CommandResult {
        CommandResult::success(format!(
            "Status\n  Model: {}\n  Context: 0 / {}\n  Verification: not_run\n  Skills: 0 loaded",
            if self.current_model.is_empty() {
                "Not selected"
            } else {
                self.current_model.as_str()
            },
            self.settings.get_max_context_tokens()
        ))
    }
}

pub struct QuitCommand;

#[async_trait]
impl Command for QuitCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("quit", "Exit the application");
        spec.aliases = vec!["exit".to_string(), "q".to_string()];
        spec.category = "Session".to_string();
        spec
    }

    async fn execute(&self, _ctx: CommandContext) -> CommandResult {
        CommandResult::success("Goodbye!")
    }
}

pub struct VerifyCommand {
    tools: ToolRegistry,
}

#[async_trait]
impl Command for VerifyCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("verify", "Run verification command or auto-detected tests");
        spec.category = "Workflow".to_string();
        spec.argument_hint = "[command]".to_string();
        spec
    }

    async fn execute(&self, ctx: CommandContext) -> CommandResult {
        let Some(tool) = self.tools.get_arc("Verify") else {
            return CommandResult::error("Verify tool is not available");
        };
        let command = ctx.args_text();
        let args = if command.trim().is_empty() {
            json!({})
        } else {
            json!({"command": command})
        };
        match tool.execute(args).await {
            Ok(result) => {
                let is_error = result.to_ascii_lowercase().starts_with("verification: error")
                    || result.to_ascii_lowercase().starts_with("error:");
                if is_error {
                    CommandResult::error(result)
                } else {
                    CommandResult::success(result)
                }
            }
            Err(error) => CommandResult::error(format!("Verification error: {error}")),
        }
    }
}

pub struct DiffCommand {
    tools: ToolRegistry,
}

#[async_trait]
impl Command for DiffCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("diff", "Show tracked file changes");
        spec.category = "Repo".to_string();
        spec.argument_hint = "[file]".to_string();
        spec
    }

    async fn execute(&self, ctx: CommandContext) -> CommandResult {
        let Some(tool) = self.tools.get_arc("Diff") else {
            return CommandResult::error("Diff tool is not available");
        };
        let args = if let Some(file_path) = ctx.args.first() {
            json!({"file_path": file_path})
        } else {
            json!({})
        };
        match tool.execute(args).await {
            Ok(result) => {
                if result.to_ascii_lowercase().starts_with("error:") {
                    CommandResult::error(result)
                } else {
                    CommandResult::success(result)
                }
            }
            Err(error) => CommandResult::error(format!("Diff error: {error}")),
        }
    }
}

pub struct RevertCommand {
    tools: ToolRegistry,
}

#[async_trait]
impl Command for RevertCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("revert", "Revert a file to CodeFlow's session snapshot");
        spec.category = "Repo".to_string();
        spec.argument_hint = "<file>".to_string();
        spec
    }

    async fn execute(&self, ctx: CommandContext) -> CommandResult {
        if ctx.args.is_empty() {
            return CommandResult::success("Usage: /revert <absolute-file-path>");
        }
        let Some(tool) = self.tools.get_arc("RevertOwnChanges") else {
            return CommandResult::error("RevertOwnChanges tool is not available");
        };
        match tool.execute(json!({"file_path": ctx.args[0]})).await {
            Ok(result) => {
                if result.to_ascii_lowercase().starts_with("error:") {
                    CommandResult::error(result)
                } else {
                    CommandResult::success(result)
                }
            }
            Err(error) => CommandResult::error(format!("Revert error: {error}")),
        }
    }
}

pub struct FormatCommand {
    tools: ToolRegistry,
}

#[async_trait]
impl Command for FormatCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("format", "Format a source file");
        spec.category = "Repo".to_string();
        spec.argument_hint = "<file>".to_string();
        spec
    }

    async fn execute(&self, ctx: CommandContext) -> CommandResult {
        if ctx.args.is_empty() {
            return CommandResult::success("Usage: /format <absolute-file-path>");
        }
        let Some(tool) = self.tools.get_arc("Format") else {
            return CommandResult::error("Format tool is not available");
        };
        match tool.execute(json!({"file_path": ctx.args[0]})).await {
            Ok(result) => {
                if result.to_ascii_lowercase().starts_with("error:") {
                    CommandResult::error(result)
                } else {
                    CommandResult::success(result)
                }
            }
            Err(error) => CommandResult::error(format!("Format error: {error}")),
        }
    }
}

pub struct MentionCommand {
    session_manager: SharedSessionManager,
}

#[async_trait]
impl Command for MentionCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("mention", "Add files or directories to context");
        spec.category = "Context".to_string();
        spec.argument_hint = "<file|dir>...".to_string();
        spec
    }

    async fn execute(&self, ctx: CommandContext) -> CommandResult {
        const MAX_FILES: usize = 40;
        const MAX_BYTES: u64 = 512_000;

        if ctx.args.is_empty() {
            return CommandResult::success("Usage: /mention <file|dir> [...]");
        }

        let base_dir = self.session_cwd().unwrap_or_else(|| {
            std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
        });
        let mut loaded = Vec::new();
        let mut skipped = Vec::new();

        for raw_path in &ctx.args {
            for path in expand_mention_paths(raw_path, &base_dir) {
                if loaded.len() >= MAX_FILES {
                    skipped.push(format!("{} (limit reached)", path.display()));
                    continue;
                }
                let metadata = match fs::metadata(&path) {
                    Ok(metadata) => metadata,
                    Err(error) => {
                        skipped.push(format!("{} ({error})", path.display()));
                        continue;
                    }
                };
                if metadata.len() > MAX_BYTES {
                    skipped.push(format!("{} (too large)", path.display()));
                    continue;
                }
                let content = match fs::read_to_string(&path) {
                    Ok(content) => content,
                    Err(error) => {
                        skipped.push(format!("{} ({error})", path.display()));
                        continue;
                    }
                };
                let last_modified = metadata
                    .modified()
                    .ok()
                    .and_then(|mtime| mtime.duration_since(UNIX_EPOCH).ok())
                    .map(|duration| duration.as_secs_f64())
                    .unwrap_or_default();
                let path_text = normalize_command_path(&path).display().to_string();
                let mut manager = match self.session_manager.lock() {
                    Ok(manager) => manager,
                    Err(error) => return CommandResult::error(format!("Session manager error: {error}")),
                };
                manager.add_file(path_text.clone(), content, last_modified);
                loaded.push(path_text);
            }
        }

        if loaded.is_empty() {
            let detail = skipped
                .iter()
                .take(10)
                .map(|item| format!("  - {item}"))
                .collect::<Vec<_>>()
                .join("\n");
            return CommandResult::error(format!("No files mentioned.\n{detail}").trim_end().to_string());
        }

        let plural = if loaded.len() == 1 { "file" } else { "files" };
        let mut message = format!(
            "Mentioned {} {plural}:\n{}",
            loaded.len(),
            loaded
                .iter()
                .map(|path| format!("  - {path}"))
                .collect::<Vec<_>>()
                .join("\n")
        );
        if !skipped.is_empty() {
            message.push_str(&format!("\nSkipped {} item(s).", skipped.len()));
        }
        CommandResult::success(message)
    }
}

impl MentionCommand {
    fn session_cwd(&self) -> Option<PathBuf> {
        self.session_manager
            .lock()
            .ok()
            .and_then(|manager| manager.current_session().map(|session| PathBuf::from(&session.cwd)))
            .filter(|path| !path.as_os_str().is_empty())
    }
}

pub struct SessionsCommand {
    session_manager: SharedSessionManager,
}

#[async_trait]
impl Command for SessionsCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("sessions", "List saved sessions");
        spec.category = "Session".to_string();
        spec
    }

    async fn execute(&self, _ctx: CommandContext) -> CommandResult {
        let manager = match self.session_manager.lock() {
            Ok(manager) => manager,
            Err(error) => return CommandResult::error(format!("Session manager error: {error}")),
        };
        match manager.list_sessions() {
            Ok(sessions) => {
                if sessions.is_empty() {
                    return CommandResult::success("No saved sessions");
                }
                let mut lines = vec!["Saved sessions:".to_string()];
                for session in sessions {
                    lines.push(format!(
                        "  - {} [{}] {} ({} messages)",
                        session.id, session.model, session.title, session.message_count
                    ));
                }
                CommandResult::success(lines.join("\n"))
            }
            Err(error) => CommandResult::error(format!("Session list error: {error}")),
        }
    }
}

pub struct ExportCommand {
    session_manager: SharedSessionManager,
}

#[async_trait]
impl Command for ExportCommand {
    fn spec(&self) -> CommandSpec {
        let mut spec = CommandSpec::new("export", "Export conversation history");
        spec.category = "Session".to_string();
        spec.argument_hint = "[path.md]".to_string();
        spec
    }

    async fn execute(&self, ctx: CommandContext) -> CommandResult {
        let manager = match self.session_manager.lock() {
            Ok(manager) => manager,
            Err(error) => return CommandResult::error(format!("Session manager error: {error}")),
        };
        let Some(session) = manager.current_session() else {
            return CommandResult::error("No active session to export.");
        };
        let export_path = if let Some(raw) = ctx.args.first() {
            std::path::PathBuf::from(raw)
        } else {
            match std::env::current_dir() {
                Ok(cwd) => cwd
                    .join(".codeflow")
                    .join("exports")
                    .join(format!("{}.md", session.id)),
                Err(error) => return CommandResult::error(format!("Export error: {error}")),
            }
        };
        let export_path = if export_path.is_absolute() {
            export_path
        } else {
            match std::env::current_dir() {
                Ok(cwd) => cwd.join(export_path),
                Err(error) => return CommandResult::error(format!("Export error: {error}")),
            }
        };
        if let Some(parent) = export_path.parent() {
            if let Err(error) = std::fs::create_dir_all(parent) {
                return CommandResult::error(format!("Export error: {error}"));
            }
        }

        let mut lines = vec![
            "# CodeFlow Session Export".to_string(),
            String::new(),
            format!("- Session: {}", session.id),
            format!("- Title: {}", if session.title.is_empty() { &session.id } else { &session.title }),
            format!("- Model: {}", session.model),
            String::new(),
        ];
        if !session.summary.is_empty() {
            lines.extend(["## Summary".to_string(), String::new(), session.summary.clone(), String::new()]);
        }
        lines.extend(["## Messages".to_string(), String::new()]);
        for message in &session.messages {
            let suffix = if message.kind == "chat" {
                String::new()
            } else {
                format!(" ({})", message.kind)
            };
            lines.extend([
                format!("### {}{}", capitalize(&message.role), suffix),
                String::new(),
                message.content.clone(),
                String::new(),
            ]);
        }
        if let Err(error) = std::fs::write(&export_path, lines.join("\n").trim_end().to_string() + "\n") {
            return CommandResult::error(format!("Export error: {error}"));
        }
        CommandResult::success(format!("Exported session to {}", export_path.display()))
    }
}

fn capitalize(value: &str) -> String {
    let mut chars = value.chars();
    match chars.next() {
        Some(first) => first.to_uppercase().collect::<String>() + chars.as_str(),
        None => String::new(),
    }
}

fn expand_mention_paths(raw_path: &str, base_dir: &Path) -> Vec<PathBuf> {
    let raw = PathBuf::from(raw_path);
    let path = if raw.is_absolute() {
        raw
    } else {
        base_dir.join(raw)
    };
    let path = normalize_command_path(&path);
    if path.is_file() {
        return vec![path];
    }
    if path.is_dir() {
        let mut results = Vec::new();
        let mut seen = HashSet::new();
        collect_mention_dir(&path, &path, &mut results, &mut seen);
        return results;
    }
    vec![path]
}

fn collect_mention_dir(
    root: &Path,
    dir: &Path,
    results: &mut Vec<PathBuf>,
    seen: &mut HashSet<PathBuf>,
) {
    const MAX_FILES: usize = 40;
    if results.len() >= MAX_FILES {
        return;
    }
    let Ok(entries) = fs::read_dir(dir) else {
        return;
    };
    let mut entries = entries.filter_map(Result::ok).collect::<Vec<_>>();
    entries.sort_by_key(|entry| entry.path());
    for entry in entries {
        if results.len() >= MAX_FILES {
            break;
        }
        let path = entry.path();
        if path.is_symlink() || mention_path_should_skip(root, &path) {
            continue;
        }
        let real = path.canonicalize().unwrap_or_else(|_| normalize_command_path(&path));
        if !seen.insert(real) {
            continue;
        }
        if path.is_dir() {
            collect_mention_dir(root, &path, results, seen);
        } else if path.is_file() {
            results.push(normalize_command_path(&path));
        }
    }
}

fn mention_path_should_skip(root: &Path, path: &Path) -> bool {
    const SKIP_DIRS: &[&str] = &[
        "node_modules",
        "__pycache__",
        ".tox",
        "venv",
        ".venv",
        "dist",
        "build",
        ".mypy_cache",
    ];
    path.strip_prefix(root)
        .ok()
        .into_iter()
        .flat_map(|relative| relative.components())
        .filter_map(|component| component.as_os_str().to_str())
        .any(|part| part.starts_with('.') || SKIP_DIRS.contains(&part))
}

fn normalize_command_path(path: &Path) -> PathBuf {
    path.canonicalize().unwrap_or_else(|_| {
        let mut result = PathBuf::new();
        for component in path.components() {
            match component {
                std::path::Component::CurDir => {}
                std::path::Component::ParentDir => {
                    result.pop();
                }
                other => result.push(other.as_os_str()),
            }
        }
        result
    })
}
