use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use anyhow::Result;
use serde_json::json;

use crate::agent::history::{SessionManager, SharedSessionManager};
use crate::agent::subagent::{SubAgentSystem, AgentRoleLoader};
use crate::agent::Agent;
use crate::commands::{CommandRegistry, CommandService, build_builtin_command_registry};
use crate::config::Settings;
use crate::model::OpenAiClient;
use crate::project_context::load_project_context;
use crate::stats::StatsTracker;
use crate::tools::{
    AgentTool, AskUserQuestionTool, BashTool, DiffTool, EditTool, EnterPlanModeTool,
    ExitPlanModeTool, FileState, FormatTool, GlobTool, GrepTool, LsTool, MonitorTool,
    MultiEditTool, PatchApplyTool, ReadBatchTool, ReadTool, RepoMapTool, RevertOwnChangesTool,
    SkillTool, TodoWriteTool, ToolRegistry, VerifyTool, WebFetchTool, WebSearchTool, WriteTool,
};

pub struct Runtime {
    pub settings: Settings,
    pub model_client: OpenAiClient,
    pub agent: Agent,
    pub tools: ToolRegistry,
    pub command_service: CommandService,
    pub session_manager: SharedSessionManager,
    pub workspace_root: PathBuf,
    pub stats: StatsTracker,
    pub subagent_system: Option<Arc<SubAgentSystem>>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HeadlessResult {
    pub success: bool,
    pub content: String,
    pub error: String,
    pub exit_code: i32,
}

pub fn build_runtime(settings: Settings, cwd: impl AsRef<Path>) -> Result<Runtime> {
    build_runtime_with_history_dir(settings, cwd, None::<PathBuf>)
}

pub fn build_runtime_with_history_dir(
    settings: Settings,
    cwd: impl AsRef<Path>,
    history_dir: Option<impl Into<PathBuf>>,
) -> Result<Runtime> {
    build_runtime_with_history_dir_and_continue(settings, cwd, history_dir, false)
}

pub fn build_runtime_with_continue(
    settings: Settings,
    cwd: impl AsRef<Path>,
    continue_last: bool,
) -> Result<Runtime> {
    build_runtime_with_history_dir_and_continue(settings, cwd, None::<PathBuf>, continue_last)
}

pub fn build_runtime_with_history_dir_and_continue(
    settings: Settings,
    cwd: impl AsRef<Path>,
    history_dir: Option<impl Into<PathBuf>>,
    continue_last: bool,
) -> Result<Runtime> {
    let workspace_root = cwd.as_ref().to_path_buf();
    let model_client = OpenAiClient::new(
        settings.model.base_url.clone(),
        settings.model.api_key.clone(),
        settings.retry.clone(),
        settings.model.request_params.clone(),
        settings.model.endpoints.clone(),
        settings.model.current_endpoint.clone(),
    )?;
    let mut model_client = model_client;
    model_client.set_current_model(settings.model.current_model.clone());

    let tools = build_tool_registry(&settings, &workspace_root);
    let mut session_manager = if let Some(history_dir) = history_dir {
        SessionManager::new(history_dir.into(), 50)?
    } else {
        SessionManager::global(50)?
    };
    session_manager.set_default_cwd(workspace_root.display().to_string());
    let restored_messages = if continue_last {
        let cwd_text = workspace_root.display().to_string();
        let last_id = session_manager.find_last_session_for_cwd(&cwd_text)?;
        if let Some(session_id) = last_id {
            session_manager
                .load_session(&session_id)?
                .map(|session| session.chat_messages())
                .unwrap_or_default()
        } else {
            Vec::new()
        }
    } else {
        Vec::new()
    };
    if session_manager.current_session().is_none() {
        session_manager.create_session(
            model_client.current_model.clone(),
            workspace_root.display().to_string(),
        );
    }
    let session_manager = Arc::new(Mutex::new(session_manager));
    let command_registry = build_builtin_command_registry(
        settings.clone(),
        model_client.current_model.clone(),
        tools.clone(),
        session_manager.clone(),
    );
    let command_service = CommandService::new(command_registry);

    // Build agent with context manager
    let max_tokens = settings.get_max_context_tokens();
    let mut agent = Agent::with_context(
        crate::agent::context::ContextManager::with_settings(
            max_tokens,
            settings.agent.compress_threshold,
            settings.agent.warn_threshold,
            settings.agent.prune_protect_tokens,
            settings.agent.prune_minimum_tokens,
        ),
        tools.clone(),
    );
    agent.default_timeout_ms = Some(settings.tools.default_timeout_ms);
    agent.auto_compress = settings.agent.auto_compress;
    agent.set_project_context(load_project_context(&workspace_root)?);
    if !restored_messages.is_empty() {
        agent.restore_messages(restored_messages);
    }

    let mut runtime = Runtime {
        settings,
        model_client,
        agent,
        tools,
        command_service,
        session_manager,
        workspace_root,
        stats: StatsTracker::new(),
        subagent_system: None,
    };

    // Initialize SubAgentSystem
    let role_loader = AgentRoleLoader::new(runtime.settings.agents.clone());
    let subagent_system = Arc::new(
        SubAgentSystem::new(
            Arc::new(runtime.model_client.clone()),
            role_loader,
            runtime.settings.subagent.max_threads as usize,
            runtime.settings.subagent.max_depth as usize,
            runtime.settings.subagent.default_max_turns,
            runtime.settings.subagent.default_timeout as f64,
            None,
        )
    );
    runtime.subagent_system = Some(subagent_system);

    Ok(runtime)
}

pub fn build_tool_registry(settings: &Settings, workspace_root: &Path) -> ToolRegistry {
    let state = FileState::default();
    let mut tools = ToolRegistry::new();

    // File operations
    tools.register(ReadTool::new(workspace_root, state.clone()));
    tools.register(ReadBatchTool::new(workspace_root, state.clone()));
    tools.register(WriteTool::new(workspace_root, state.clone(), &settings.tools.security_level));
    tools.register(EditTool::new(workspace_root, state.clone(), &settings.tools.security_level));
    tools.register(MultiEditTool::new(workspace_root, state.clone(), &settings.tools.security_level));
    tools.register(LsTool::new(workspace_root));
    tools.register(DiffTool::new(workspace_root, state.clone()));
    tools.register(PatchApplyTool::new(workspace_root, state.clone()));
    tools.register(RevertOwnChangesTool::new(workspace_root, state.clone()));
    tools.register(FormatTool::new(workspace_root, state.clone()));

    // Search
    tools.register(GlobTool::new(workspace_root));
    tools.register(GrepTool::new(workspace_root));
    tools.register(RepoMapTool::new(workspace_root));

    // Background tasks — create MonitorTool first so BashTool can share its task store.
    let monitor = MonitorTool::new();
    let task_store = monitor.task_store();

    // Shell & verification
    tools.register(
        BashTool::new(
            settings.tools.shell.timeout * 1000,
            settings.tools.shell.blocked_commands.clone(),
        )
        .with_task_store(task_store),
    );
    tools.register(VerifyTool::new(workspace_root, settings.tools.default_timeout_ms));

    // Task management
    tools.register(TodoWriteTool::new());

    // Interaction
    tools.register(AskUserQuestionTool::new());

    // Agent & collaboration
    tools.register(AgentTool::new());
    tools.register(EnterPlanModeTool::new());
    tools.register(ExitPlanModeTool::new());

    // Web
    tools.register(WebFetchTool::new());
    tools.register(WebSearchTool::new());

    tools.register(monitor);

    // Skills
    let mut skill_loader = crate::tools::skills::SkillLoader::new();
    skill_loader.load_all();
    tools.register(SkillTool::new(skill_loader));

    tools
}

pub async fn run_headless(settings: Settings, message: &str) -> Result<()> {
    let result = run_headless_result(settings, message).await?;
    if !result.content.is_empty() {
        println!("{}", result.content);
    }
    if !result.error.is_empty() {
        eprintln!("{}", result.error);
    }
    Ok(())
}

pub async fn run_headless_result(settings: Settings, message: &str) -> Result<HeadlessResult> {
    let mut runtime = build_runtime(settings, std::env::current_dir()?)?;
    run_headless_with_runtime(&mut runtime, message).await
}

pub async fn run_headless_with_runtime(
    runtime: &mut Runtime,
    message: &str,
) -> Result<HeadlessResult> {
    if message.trim_start().starts_with('/') {
        let execution = runtime.command_service.execute(message).await;
        if let Some(result) = execution.result {
            return Ok(HeadlessResult {
                success: result.success,
                content: result.message.clone(),
                error: if result.success { String::new() } else { result.message },
                exit_code: if result.success { 0 } else { 1 },
            });
        }
        return Ok(HeadlessResult {
            success: true,
            content: String::new(),
            error: String::new(),
            exit_code: 0,
        });
    }

    match runtime
        .agent
        .process_loop(&runtime.model_client, message, 50)
        .await
    {
        Ok(turn) => {
            record_agent_turn(&runtime.session_manager, message, &turn.content, &turn.tool_results);
            let mut parts = Vec::new();
            if !turn.content.is_empty() {
                parts.push(turn.content);
            }
            for result in turn.tool_results {
                if !result.is_empty() {
                    parts.push(result);
                }
            }
            Ok(HeadlessResult {
                success: true,
                content: parts.join("\n"),
                error: String::new(),
                exit_code: 0,
            })
        }
        Err(error) => {
            record_agent_error(&runtime.session_manager, message, &error.to_string());
            Ok(HeadlessResult {
                success: false,
                content: String::new(),
                error: error.to_string(),
                exit_code: 1,
            })
        }
    }
}

pub async fn run_repl(settings: Settings) -> Result<()> {
    let mut runtime = build_runtime(settings, std::env::current_dir()?)?;
    println!(
        "━━━ CodeFlow Rust v{} ━━━  Model: {} ━━━",
        crate::VERSION,
        if runtime.model_client.current_model.is_empty() {
            "not set"
        } else {
            runtime.model_client.current_model.as_str()
        }
    );
    println!("Type /help for commands. Ctrl+D to exit.");

    let mut line = String::new();
    loop {
        print!("> ");
        io::stdout().flush()?;
        line.clear();
        if io::stdin().read_line(&mut line)? == 0 {
            break;
        }
        let input = line.trim();
        if input.is_empty() {
            continue;
        }
        if input.starts_with('/') {
            let execution = runtime.command_service.execute(input).await;
            if let Some(result) = execution.result {
                if !result.message.is_empty() {
                    println!("{}", result.message);
                }
                if execution.command_name.as_deref() == Some("quit") {
                    break;
                }
            }
            continue;
        }
        match runtime
            .agent
            .process_loop(&runtime.model_client, input, 50)
            .await
        {
            Ok(turn) => {
                record_agent_turn(&runtime.session_manager, input, &turn.content, &turn.tool_results);
                if !turn.content.is_empty() {
                    println!("{}", turn.content);
                }
                for result in turn.tool_results {
                    if !result.is_empty() {
                        println!("{}", result);
                    }
                }
            }
            Err(error) => {
                record_agent_error(&runtime.session_manager, input, &error.to_string());
                println!("{}", json!({"error": error.to_string()}));
            }
        }
    }
    Ok(())
}

fn record_agent_turn(
    session_manager: &SharedSessionManager,
    user_input: &str,
    assistant_content: &str,
    tool_results: &[String],
) {
    let Ok(mut manager) = session_manager.lock() else {
        return;
    };
    manager.add_message("user", user_input, "chat", None, None, None);
    if !assistant_content.is_empty() {
        manager.add_message("assistant", assistant_content, "chat", None, None, None);
    }
    for result in tool_results {
        manager.add_message("tool", result, "chat", None, None, None);
    }
    let _ = manager.save_current(None);
}

fn record_agent_error(session_manager: &SharedSessionManager, user_input: &str, error: &str) {
    let Ok(mut manager) = session_manager.lock() else {
        return;
    };
    manager.add_message("user", user_input, "chat", None, None, None);
    manager.add_message("assistant", format!("Error: {error}"), "chat", None, None, None);
    let _ = manager.save_current(None);
}

#[allow(dead_code)]
pub fn command_registry_from_runtime(runtime: &Runtime) -> &CommandRegistry {
    &runtime.command_service.registry
}
