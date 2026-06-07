use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use anyhow::Result;
use async_trait::async_trait;
use regex::Regex;
use serde::Deserialize;

mod builtin;

pub use builtin::{
    AboutCommand, AuthCommand, BuildCommand, ClearCommand, CompactCommand, EndpointsCommand,
    HelpCommand, InitCommand, ModelCommand, NewCommand, PlanCommand, PsCommand, QuitCommand,
    ResumeCommand, ReviewCommand, SkillsCommand, StatsCommand, StatusCommand, StopCommand,
    ToolsCommand, build_builtin_command_registry,
};

use crate::config::Settings;

// ------------------------------------------------------------------
// Markdown command frontmatter
// ------------------------------------------------------------------

#[derive(Debug, Clone, Default, Deserialize)]
pub struct MarkdownCommandFrontmatter {
    #[serde(default)]
    pub description: String,
    #[serde(default)]
    pub aliases: Vec<String>,
    #[serde(default)]
    pub category: String,
    #[serde(default, rename = "argument-hint")]
    pub argument_hint: String,
    #[serde(default, rename = "allowed-tools")]
    pub allowed_tools: Option<Vec<String>>,
    #[serde(default)]
    pub mode: Option<String>,
    #[serde(default)]
    pub model: Option<String>,
    #[serde(default, rename = "subagent")]
    pub is_subagent: Option<bool>,
    #[serde(default, rename = "allow-writes")]
    pub allow_writes: Option<bool>,
}

// ------------------------------------------------------------------
// Markdown command
// ------------------------------------------------------------------

pub struct MarkdownCommand {
    spec: CommandSpec,
    instructions: String,
    pub frontmatter: MarkdownCommandFrontmatter,
}

impl MarkdownCommand {
    pub fn new(name: String, frontmatter: MarkdownCommandFrontmatter, instructions: String) -> Self {
        let mut spec = CommandSpec::new(&name, &frontmatter.description);
        spec.aliases = frontmatter.aliases.clone();
        spec.category = if frontmatter.category.is_empty() {
            "Custom".to_string()
        } else {
            frontmatter.category.clone()
        };
        spec.argument_hint = frontmatter.argument_hint.clone();
        spec.source = "markdown".to_string();
        Self { spec, instructions, frontmatter }
    }
}

#[async_trait]
impl Command for MarkdownCommand {
    fn spec(&self) -> CommandSpec {
        self.spec.clone()
    }

    async fn execute(&self, ctx: CommandContext) -> CommandResult {
        let args_text = ctx.args_text();
        let mut content = self.instructions.clone();

        // Template variable replacement
        content = content.replace("$ARGUMENTS", &args_text);

        // Positional arguments: $1, $2, ...
        for (i, arg) in ctx.args.iter().enumerate() {
            content = content.replace(&format!("${}", i + 1), arg);
        }

        // @file inline: replace @relative/path with file content
        let re_at = Regex::new(r"@([\w./][\w./\-]*)").unwrap();
        let mut replaced = String::new();
        let mut last_end = 0;
        for cap in re_at.captures_iter(&content.clone()) {
            let m = cap.get(0).unwrap();
            replaced.push_str(&content[last_end..m.start()]);
            let file_path = &cap[1];
            let resolved = Path::new(file_path);
            match fs::read_to_string(resolved) {
                Ok(file_content) => replaced.push_str(&file_content),
                Err(_) => replaced.push_str(m.as_str()),
            }
            last_end = m.end();
        }
        replaced.push_str(&content[last_end..]);
        content = replaced;

        // !`shell` inline: execute shell commands and replace
        let re_shell = Regex::new(r"!`([^`]+)`").unwrap();
        let mut replaced = String::new();
        let mut last_end = 0;
        for cap in re_shell.captures_iter(&content.clone()) {
            let m = cap.get(0).unwrap();
            replaced.push_str(&content[last_end..m.start()]);
            let shell_cmd = &cap[1];
            match tokio::process::Command::new("sh")
                .arg("-c")
                .arg(shell_cmd)
                .output()
                .await
            {
                Ok(output) if output.status.success() => {
                    let stdout = String::from_utf8_lossy(&output.stdout);
                    replaced.push_str(stdout.trim_end());
                }
                Ok(output) => {
                    let stderr = String::from_utf8_lossy(&output.stderr);
                    replaced.push_str(&format!("(shell error: {})", stderr.trim()));
                }
                Err(error) => {
                    replaced.push_str(&format!("(shell error: {error})"));
                }
            }
            last_end = m.end();
        }
        replaced.push_str(&content[last_end..]);
        content = replaced;

        // Subagent mode prefix
        if self.frontmatter.is_subagent == Some(true) {
            content = format!("[SubAgent]\n{content}");
        }

        // Include mode/model info if set
        if let Some(mode) = &self.frontmatter.mode {
            content.push_str(&format!("\n\nMode: {mode}"));
        }
        if let Some(model) = &self.frontmatter.model {
            content.push_str(&format!("\n\nModel: {model}"));
        }

        CommandResult::success(content)
    }
}

// ------------------------------------------------------------------
// Markdown command loader
// ------------------------------------------------------------------

pub fn load_markdown_commands(dir: &Path) -> Vec<MarkdownCommand> {
    if !dir.is_dir() {
        return Vec::new();
    }
    let mut commands = Vec::new();
    let Ok(entries) = fs::read_dir(dir) else {
        return commands;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if !path.is_file() {
            continue;
        }
        let ext = path.extension().and_then(|e| e.to_str()).unwrap_or_default();
        if ext != "md" {
            continue;
        }
        let name = path.file_stem().and_then(|s| s.to_str()).unwrap_or_default().to_string();
        if name.is_empty() {
            continue;
        }
        let Ok(content) = fs::read_to_string(&path) else {
            continue;
        };
        let (frontmatter, instructions) = parse_markdown_frontmatter(&content);
        commands.push(MarkdownCommand::new(name, frontmatter, instructions));
    }
    commands
}

pub fn load_all_markdown_commands(home: &Path, cwd: &Path) -> Vec<MarkdownCommand> {
    let mut commands = Vec::new();

    // Global commands
    let global_dir = home.join(".codeflow").join("commands");
    commands.extend(load_markdown_commands(&global_dir));

    // Project commands
    let project_dir = cwd.join(".codeflow").join("commands");
    commands.extend(load_markdown_commands(&project_dir));

    commands
}

fn parse_markdown_frontmatter(content: &str) -> (MarkdownCommandFrontmatter, String) {
    let content = content.trim_start();
    if let Some(rest) = content.strip_prefix("---") {
        if let Some(end_idx) = rest.find("\n---") {
            let frontmatter_text = &rest[..end_idx];
            let body = rest[end_idx + 4..].trim();
            let frontmatter = serde_yaml::from_str::<MarkdownCommandFrontmatter>(frontmatter_text)
                .unwrap_or_default();
            return (frontmatter, body.to_string());
        }
    }
    (MarkdownCommandFrontmatter::default(), content.to_string())
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CommandSpec {
    pub name: String,
    pub description: String,
    pub aliases: Vec<String>,
    pub category: String,
    pub usage: String,
    pub argument_hint: String,
    pub source: String,
    pub run_policy: String,
}

impl CommandSpec {
    pub fn new(name: impl Into<String>, description: impl Into<String>) -> Self {
        let name = name.into();
        Self {
            usage: format!("/{name}"),
            name,
            description: description.into(),
            aliases: Vec::new(),
            category: "General".to_string(),
            argument_hint: String::new(),
            source: "builtin".to_string(),
            run_policy: "immediate".to_string(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CommandAction {
    pub action_type: String,
    pub payload: Option<serde_json::Value>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CommandContext {
    pub args: Vec<String>,
    pub raw_input: String,
    pub command_name: String,
    pub input_name: String,
}

impl CommandContext {
    pub fn args_text(&self) -> String {
        self.args.join(" ")
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CommandResult {
    pub success: bool,
    pub message: String,
    pub require_input: bool,
    pub prompt: String,
    pub actions: Vec<CommandAction>,
}

impl CommandResult {
    pub fn success(message: impl Into<String>) -> Self {
        Self {
            success: true,
            message: message.into(),
            require_input: false,
            prompt: String::new(),
            actions: Vec::new(),
        }
    }

    pub fn error(message: impl Into<String>) -> Self {
        Self {
            success: false,
            message: message.into(),
            require_input: false,
            prompt: String::new(),
            actions: Vec::new(),
        }
    }
}

#[async_trait]
pub trait Command: Send + Sync {
    fn spec(&self) -> CommandSpec;

    async fn execute(&self, ctx: CommandContext) -> CommandResult;
}

#[derive(Default)]
pub struct CommandRegistry {
    commands: BTreeMap<String, Box<dyn Command>>,
    aliases: BTreeMap<String, String>,
}

impl CommandRegistry {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn register<C: Command + 'static>(&mut self, command: C) {
        let spec = command.spec();
        let name = spec.name.to_ascii_lowercase();
        for alias in &spec.aliases {
            self.aliases
                .insert(alias.to_ascii_lowercase(), name.clone());
        }
        self.commands.insert(name, Box::new(command));
    }

    pub fn resolve_name(&self, name: &str) -> Option<String> {
        let key = name.to_ascii_lowercase();
        if self.commands.contains_key(&key) {
            Some(key)
        } else {
            self.aliases.get(&key).cloned()
        }
    }

    pub fn get(&self, name: &str) -> Option<&dyn Command> {
        self.resolve_name(name)
            .and_then(|key| self.commands.get(&key).map(|command| command.as_ref()))
    }

    pub fn parse(&self, text: &str) -> (Option<String>, Vec<String>) {
        let text = text.trim();
        if !text.starts_with('/') {
            return (None, Vec::new());
        }
        let raw = &text[1..];
        let parts = shell_words::split(raw)
            .unwrap_or_else(|_| raw.split_whitespace().map(ToString::to_string).collect());
        if parts.is_empty() {
            return (None, Vec::new());
        }
        (Some(parts[0].clone()), parts[1..].to_vec())
    }

    /// Access the internal commands map for iteration.
    pub fn commands(&self) -> &BTreeMap<String, Box<dyn Command>> {
        &self.commands
    }

    pub fn fuzzy_match(&self, prefix: &str) -> Vec<CommandSpec> {
        let prefix = prefix.to_ascii_lowercase().trim_start_matches('/').to_string();
        self.commands
            .values()
            .map(|command| command.spec())
            .filter(|spec| {
                spec.name.to_ascii_lowercase().starts_with(&prefix)
                    || spec
                        .aliases
                        .iter()
                        .any(|alias| alias.to_ascii_lowercase().starts_with(&prefix))
            })
            .collect()
    }

    pub fn format_command_list(&self, commands: Option<Vec<CommandSpec>>) -> String {
        let specs = commands.unwrap_or_else(|| {
            self.commands
                .values()
                .map(|command| command.spec())
                .collect::<Vec<_>>()
        });
        specs
            .into_iter()
            .map(|spec| {
                let alias_text = if spec.aliases.is_empty() {
                    String::new()
                } else {
                    format!(" ({})", spec.aliases.join(", "))
                };
                let hint = if spec.argument_hint.is_empty() {
                    String::new()
                } else {
                    format!(" {}", spec.argument_hint)
                };
                let category = if spec.category.is_empty() {
                    String::new()
                } else {
                    format!("[{}] ", spec.category)
                };
                format!(
                    "  {category}/{}{}{} - {}",
                    spec.name, hint, alias_text, spec.description
                )
            })
            .collect::<Vec<_>>()
            .join("\n")
    }
}

pub struct CommandService {
    pub registry: CommandRegistry,
}

impl CommandService {
    pub fn new(registry: CommandRegistry) -> Self {
        Self { registry }
    }

    pub async fn execute(&self, text: &str) -> CommandExecution {
        let mut command_text = text.trim().to_string();
        if !command_text.is_empty() && !command_text.starts_with('/') {
            command_text = format!("/{command_text}");
        }
        let (name, args) = self.registry.parse(&command_text);
        let Some(name) = name else {
            return CommandExecution {
                handled: true,
                result: Some(CommandResult::success(format!(
                    "Available commands:\n{}",
                    self.registry.format_command_list(None)
                ))),
                args: Vec::new(),
                ..CommandExecution::default()
            };
        };
        let Some(command) = self.registry.get(&name) else {
            let matches = self.registry.fuzzy_match(&name);
            if matches.len() == 1 {
                let command = self.registry.get(&matches[0].name).expect("matched command exists");
                let result = command
                    .execute(CommandContext {
                        args: args.clone(),
                        raw_input: command_text,
                        command_name: command.spec().name.clone(),
                        input_name: name.clone(),
                    })
                    .await;
                return CommandExecution {
                    handled: true,
                    command_name: Some(command.spec().name),
                    input_name: Some(name),
                    args,
                    result: Some(result),
                };
            }
            return CommandExecution {
                handled: true,
                input_name: Some(name.clone()),
                args,
                result: Some(self.unknown_command_result(&name)),
                ..CommandExecution::default()
            };
        };
        let spec = command.spec();
        let result = command
            .execute(CommandContext {
                args: args.clone(),
                raw_input: command_text,
                command_name: spec.name.clone(),
                input_name: name.clone(),
            })
            .await;
        CommandExecution {
            handled: true,
            command_name: Some(spec.name),
            input_name: Some(name),
            args,
            result: Some(result),
        }
    }

    fn unknown_command_result(&self, name: &str) -> CommandResult {
        let matches = self.registry.fuzzy_match(name);
        if matches.is_empty() {
            CommandResult::error(format!(
                "Unknown command: /{name}\n\nAvailable commands:\n{}",
                self.registry.format_command_list(None)
            ))
        } else {
            CommandResult::error(format!(
                "Unknown command: /{name}\n\nDid you mean:\n{}",
                self.registry.format_command_list(Some(matches))
            ))
        }
    }
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct CommandExecution {
    pub handled: bool,
    pub command_name: Option<String>,
    pub input_name: Option<String>,
    pub args: Vec<String>,
    pub result: Option<CommandResult>,
}

pub struct StaticCommand {
    spec: CommandSpec,
    message: String,
}

impl StaticCommand {
    pub fn new(spec: CommandSpec, message: impl Into<String>) -> Self {
        Self {
            spec,
            message: message.into(),
        }
    }
}

#[async_trait]
impl Command for StaticCommand {
    fn spec(&self) -> CommandSpec {
        self.spec.clone()
    }

    async fn execute(&self, _ctx: CommandContext) -> CommandResult {
        CommandResult::success(self.message.clone())
    }
}

pub async fn run_headless(settings: Settings, message: &str) -> Result<()> {
    crate::runtime::run_headless(settings, message).await
}

pub async fn run_repl(settings: Settings) -> Result<()> {
    crate::runtime::run_repl(settings).await
}
