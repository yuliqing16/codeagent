//! SubAgentSystem — top-level facade for the subagent subsystem.

use std::collections::HashMap;
use std::sync::Arc;

use tokio::sync::Mutex;

use crate::agent::context::ContextManager;
use crate::tools::ToolRegistry;

use super::registry::AgentRegistry;
use super::role::AgentRoleLoader;
use super::thread::SubAgentThread;
use super::types::{SubAgentEvent, SubAgentResult, SubAgentTaskHandle};

/// Callback type for subagent events.
pub type EventCallback = Box<dyn Fn(SubAgentEvent) + Send + Sync>;

/// The top-level subagent system facade.
pub struct SubAgentSystem {
    model_client: Arc<dyn crate::agent::ModelResponder + Send + Sync>,
    role_loader: AgentRoleLoader,
    default_max_turns: u64,
    default_timeout: f64,
    registry: Arc<Mutex<AgentRegistry>>,
    on_event: Option<Arc<EventCallback>>,
    create_context: Option<Arc<dyn Fn() -> ContextManager + Send + Sync>>,
    create_tools: Option<Arc<dyn Fn(&ContextManager) -> ToolRegistry + Send + Sync>>,
    results: Arc<Mutex<HashMap<String, SubAgentResult>>>,
}

impl SubAgentSystem {
    pub fn new(
        model_client: Arc<dyn crate::agent::ModelResponder + Send + Sync>,
        role_loader: AgentRoleLoader,
        max_threads: usize,
        max_depth: usize,
        default_max_turns: u64,
        default_timeout: f64,
        on_event: Option<EventCallback>,
    ) -> Self {
        Self {
            model_client,
            role_loader,
            default_max_turns,
            default_timeout,
            registry: Arc::new(Mutex::new(AgentRegistry::new(max_threads, max_depth))),
            on_event: on_event.map(Arc::new),
            create_context: None,
            create_tools: None,
            results: Arc::new(Mutex::new(HashMap::new())),
        }
    }

    /// Set the factory for creating subagent contexts.
    pub fn with_context_factory(
        mut self,
        factory: impl Fn() -> ContextManager + Send + Sync + 'static,
    ) -> Self {
        self.create_context = Some(Arc::new(factory));
        self
    }

    /// Set the factory for creating subagent tool registries.
    pub fn with_tool_factory(
        mut self,
        factory: impl Fn(&ContextManager) -> ToolRegistry + Send + Sync + 'static,
    ) -> Self {
        self.create_tools = Some(Arc::new(factory));
        self
    }

    /// Spawn a new subagent.
    ///
    /// If `allow_writes_override` is `Some(true/false)`, it overrides the
    /// role config's `allow_writes` value.
    pub async fn spawn(
        &self,
        message: &str,
        agent_type: &str,
        allow_writes_override: Option<bool>,
    ) -> anyhow::Result<SubAgentTaskHandle> {
        let mut registry = self.registry.lock().await;
        let task_id = registry.reserve(None, agent_type).await?;
        let config = self.role_loader.resolve(agent_type);

        let effective_allow_writes = allow_writes_override.unwrap_or(config.allow_writes);

        let context = self
            .create_context
            .as_ref()
            .map(|f| f())
            .unwrap_or_else(ContextManager::default);

        let tools = self
            .create_tools
            .as_ref()
            .map(|f| f(&context))
            .unwrap_or_else(ToolRegistry::new);

        // Filter tool names
        let registered_names = tools.list_names();
        let is_write_or_process = |name: &str| -> bool {
            tools.get(name).is_some_and(|t| t.mutates_files() || t.runs_process())
        };
        let effective = super::types::effective_tool_names(
            &registered_names,
            config.tools.as_deref(),
            effective_allow_writes,
            &is_write_or_process,
        );

        let mut config = config;
        config.allow_writes = effective_allow_writes;
        config.tools = Some(effective);
        config.max_turns = self.default_max_turns;
        config.timeout = self.default_timeout;

        if !config.instructions.is_empty() {
            // Note: we would need a mutable context here to add overlay
            // For now, the instructions are applied via the config
        }

        registry.register(&task_id);

        let handle = registry.get_handle(&task_id).ok_or_else(|| anyhow::anyhow!("Failed to get handle for task {task_id}"))?;

        // Spawn the thread as a background task
        let model_client = self.model_client.clone();
        let results = self.results.clone();
        let registry_arc = self.registry.clone();
        let on_event = self.on_event.clone();
        let task_id_clone = task_id.clone();
        let message_owned = message.to_string();

        tokio::spawn(async move {
            let mut thread = SubAgentThread::new(
                task_id_clone.clone(),
                model_client,
                tools,
                config,
                context,
                on_event.map(|cb| cb as Arc<dyn Fn(SubAgentEvent) + Send + Sync>),
            );

            let result = thread.run(&message_owned).await;

            let mut results = results.lock().await;
            results.insert(task_id_clone.clone(), result);

            let mut registry = registry_arc.lock().await;
            registry.unregister(&task_id_clone);
        });

        Ok(handle)
    }

    /// Wait for a subagent to complete and return its result.
    pub async fn wait_completion(&self, task_id: &str, timeout_secs: f64) -> SubAgentResult {
        // First check if result is already available
        {
            let results = self.results.lock().await;
            if let Some(result) = results.get(task_id) {
                return result.clone();
            }
        }

        // Wait for completion signal
        let rx = {
            let registry = self.registry.lock().await;
            registry.get_completion_rx(task_id)
        };

        if let Some(mut rx) = rx {
            let _ = tokio::time::timeout(
                std::time::Duration::from_secs_f64(timeout_secs),
                rx.recv(),
            )
            .await;
        }

        // Check results again
        let results = self.results.lock().await;
        results.get(task_id).cloned().unwrap_or(SubAgentResult {
            task_id: task_id.to_string(),
            content: String::new(),
            success: false,
            error: Some("Agent unregistered before completion".to_string()),
            tool_calls_count: 0,
            turns_used: 0,
            files_read: Vec::new(),
            files_changed: Vec::new(),
        })
    }

    /// List active agents.
    pub async fn list_agents(&self) -> Vec<SubAgentTaskHandle> {
        let registry = self.registry.lock().await;
        registry.list_active()
    }

    /// Cancel all running agents.
    pub async fn cancel_all(&self) {
        let mut registry = self.registry.lock().await;
        let task_ids: Vec<String> = registry.list_active().into_iter().map(|h| h.task_id).collect();
        for task_id in task_ids {
            registry.cancel_subtree(&task_id);
        }
    }
}
