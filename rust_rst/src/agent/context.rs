//! Context management with layered architecture for KV-cache stability.
//!
//! Design principles (informed by Claude Code and Codex CLI architectures):
//!
//! 1. **Prefix stability**: KV-cache / prefix-cache hits require byte-identical
//!    prefixes across requests.  We merge all static system content into a
//!    single `system` message so the prefix is as long and stable as possible.
//!
//! 2. **Micro-compact** (Claude Code Layer 1): Tool results older than a
//!    configurable turn threshold are silently replaced with a compact summary
//!    every turn, preventing gradual context bloat without a full compress.
//!
//! 3. **Fork-compact** (Claude Code Layer 2): When `auto_compress` fires it
//!    preserves the stable system prefix and only replaces the conversation
//!    tail with a summary, so the cached prefix is not invalidated.

use std::collections::{BTreeMap, VecDeque};

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::model::ChatMessage;

/// How many conversation turns to keep tool results before micro-compacting.
pub const MICRO_COMPACT_AGE_TURNS: usize = 10;

/// Placeholder used when micro-compact replaces an old tool output.
pub const MICRO_COMPACT_PLACEHOLDER: &str = "[Previous tool output compacted]";

/// Placeholder used by the coarser prune_tool_outputs.
pub const PRUNE_PLACEHOLDER: &str = "[Tool output pruned to save context]";

/// How many messages to retain after compression.
pub const COMPRESS_RETAIN_COUNT: usize = 10;

const CONTINUE_PROMPT: &str = "Continue if you have next steps.";

const COMPRESSION_PROMPT: &str = "\
Create a detailed summary for continuing this coding session.

Include:
1. **Completed work**: What tasks were finished
2. **Current state**: Files modified, their current status
3. **In progress**: What is being worked on now
4. **Next steps**: Clear actions to take
5. **Constraints**: User preferences, project requirements
6. **Critical context**: File paths, error messages, architecture decisions

Be concise but preserve enough detail that work can continue seamlessly.";

/// A single message in the conversation.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Message {
    pub role: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub content: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_calls: Option<Vec<ToolCall>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_call_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reasoning_content: Option<String>,
}

impl Message {
    pub fn user(content: impl Into<String>) -> Self {
        Self {
            role: "user".to_string(),
            content: Some(content.into()),
            tool_calls: None,
            tool_call_id: None,
            reasoning_content: None,
        }
    }

    pub fn assistant(content: impl Into<String>) -> Self {
        Self {
            role: "assistant".to_string(),
            content: Some(content.into()),
            tool_calls: None,
            tool_call_id: None,
            reasoning_content: None,
        }
    }

    pub fn tool_result(call_id: impl Into<String>, content: impl Into<String>) -> Self {
        Self {
            role: "tool".to_string(),
            content: Some(content.into()),
            tool_calls: None,
            tool_call_id: Some(call_id.into()),
            reasoning_content: None,
        }
    }
}

/// A tool call in an assistant message.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ToolCall {
    pub id: String,
    #[serde(default = "default_tool_call_type")]
    pub r#type: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub arguments: String,
}

fn default_tool_call_type() -> String {
    "function".to_string()
}

/// Context for a loaded file.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FileContext {
    pub path: String,
    pub content: String,
    #[serde(default)]
    pub last_modified: f64,
    #[serde(default)]
    pub last_accessed: f64,
}

impl FileContext {
    pub fn to_context_string(&self) -> String {
        format!("--- {} ---\n{}\n--- end ---", self.path, self.content)
    }
}

/// Session facts that survive summarization.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct SessionFacts {
    facts: BTreeMap<(String, String), String>,
}

impl SessionFacts {
    pub fn record(&mut self, category: &str, key: &str, value: &str) {
        if category.is_empty() || key.is_empty() {
            return;
        }
        self.facts
            .insert((category.to_string(), key.to_string()), value.to_string());
    }

    pub fn is_empty(&self) -> bool {
        self.facts.is_empty()
    }

    pub fn render(&self) -> String {
        if self.facts.is_empty() {
            return String::new();
        }
        let mut lines = vec!["Session facts:".to_string()];
        for ((category, key), value) in &self.facts {
            lines.push(format!("- {category}:{key} = {value}"));
        }
        lines.join("\n")
    }

    pub fn clear(&mut self) {
        self.facts.clear();
    }
}

/// The main context manager orchestrating layers.
#[derive(Debug, Clone)]
pub struct ContextManager {
    /// Maximum token budget.
    pub max_tokens: u64,
    /// Compression threshold ratio (0.0-1.0).
    pub compress_threshold: f64,
    /// Warning threshold ratio (0.0-1.0).
    pub warn_threshold: f64,
    /// Tokens protected at conversation tail during prune.
    pub prune_protect_tokens: u64,
    /// Minimum tokens to prune.
    pub prune_minimum_tokens: u64,
    /// Number of turns before micro-compact kicks in.
    pub micro_compact_age: usize,

    // Layers
    pub system_prompt: String,
    pub project_docs: BTreeMap<String, String>,
    pub files: BTreeMap<String, FileContext>,
    pub messages: Vec<Message>,
    pub session_facts: SessionFacts,
    pub system_overlays: Vec<(Option<String>, String)>,
    pub plan_text: String,

    // Compression state
    pub conversation_summary: Option<String>,
    pub conversation_detailed_summary: Option<String>,

    // Environment variables
    pub env_vars: BTreeMap<String, String>,

    // Cache state
    needs_warmup: bool,
    pub micro_compact_last_msg_count: usize,
    pub prune_last_msg_count: usize,

    /// Recent response lengths for adaptive output reserve calculation.
    response_lengths: VecDeque<u64>,
}

impl Default for ContextManager {
    fn default() -> Self {
        Self {
            max_tokens: 100_000,
            compress_threshold: 0.92,
            warn_threshold: 0.80,
            prune_protect_tokens: 40_000,
            prune_minimum_tokens: 20_000,
            micro_compact_age: MICRO_COMPACT_AGE_TURNS,
            system_prompt: crate::agent::prompt_builder::DEFAULT_SYSTEM_PROMPT.to_string(),
            project_docs: BTreeMap::new(),
            files: BTreeMap::new(),
            messages: Vec::new(),
            session_facts: SessionFacts::default(),
            system_overlays: Vec::new(),
            plan_text: String::new(),
            conversation_summary: None,
            conversation_detailed_summary: None,
            env_vars: BTreeMap::new(),
            needs_warmup: false,
            micro_compact_last_msg_count: 0,
            prune_last_msg_count: 0,
            response_lengths: VecDeque::new(),
        }
    }
}

impl ContextManager {
    pub fn new(max_tokens: u64) -> Self {
        Self {
            max_tokens,
            ..Self::default()
        }
    }

    pub fn with_settings(
        max_tokens: u64,
        compress_threshold: f64,
        warn_threshold: f64,
        prune_protect_tokens: u64,
        prune_minimum_tokens: u64,
    ) -> Self {
        Self {
            max_tokens,
            compress_threshold,
            warn_threshold,
            prune_protect_tokens,
            prune_minimum_tokens,
            ..Self::default()
        }
    }

    pub fn set_system_prompt(&mut self, prompt: impl Into<String>) {
        self.system_prompt = prompt.into();
    }

    pub fn add_message(&mut self, message: Message) {
        self.messages.push(message);
        self.invalidate_cache();
    }

    pub fn add_project_doc(&mut self, name: impl Into<String>, content: impl Into<String>) {
        let name = name.into();
        let content = content.into();
        if self.project_docs.get(&name).is_some_and(|c| c == &content) {
            return; // Content unchanged
        }
        self.project_docs.insert(name, content);
        self.invalidate_cache();
    }

    pub fn add_file(&mut self, path: impl Into<String>, content: impl Into<String>, last_modified: f64) {
        let path = path.into();
        let content = content.into();
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs_f64();
        self.files.insert(
            path,
            FileContext {
                path: String::new(), // key is the path
                content,
                last_modified: if last_modified == 0.0 { now } else { last_modified },
                last_accessed: now,
            },
        );
        self.invalidate_cache();
    }

    pub fn remove_file(&mut self, path: &str) {
        self.files.remove(path);
        self.invalidate_cache();
    }

    pub fn add_system_overlay(&mut self, content: impl Into<String>, tag: Option<String>) {
        let content = content.into();
        if content.is_empty() {
            return;
        }
        if let Some(ref tag) = tag {
            self.system_overlays
                .retain(|(t, _)| t.as_ref() != Some(tag));
            self.system_overlays.push((Some(tag.clone()), content));
            self.system_overlays.sort_by(|a, b| {
                let a_key = a.0.as_deref().unwrap_or("");
                let b_key = b.0.as_deref().unwrap_or("");
                a_key.cmp(b_key)
            });
        } else {
            if self
                .system_overlays
                .iter()
                .any(|(t, c)| t.is_none() && c == &content)
            {
                return;
            }
            self.system_overlays.push((None, content));
        }
        self.invalidate_cache();
    }

    pub fn clear_system_overlay(&mut self, tag: &str) -> bool {
        let before = self.system_overlays.len();
        self.system_overlays
            .retain(|(t, _)| t.as_deref() != Some(tag));
        let removed = self.system_overlays.len() != before;
        if removed {
            self.invalidate_cache();
        }
        removed
    }

    pub fn record_fact(&mut self, category: &str, key: &str, value: &str) {
        self.session_facts.record(category, key, value);
        self.invalidate_cache();
    }

    pub fn set_plan_text(&mut self, text: impl Into<String>) {
        let text = text.into();
        if text == self.plan_text {
            return;
        }
        self.plan_text = text;
        self.invalidate_cache();
    }

    pub fn set_env_var(&mut self, key: impl Into<String>, value: impl Into<String>) {
        self.env_vars.insert(key.into(), value.into());
    }

    pub fn clear(&mut self) {
        self.messages.clear();
        self.files.clear();
        self.system_overlays.clear();
        self.session_facts.clear();
        self.plan_text.clear();
        self.conversation_summary = None;
        self.conversation_detailed_summary = None;
        self.needs_warmup = false;
        self.micro_compact_last_msg_count = 0;
        self.prune_last_msg_count = 0;
        self.response_lengths.clear();
    }

    // ------------------------------------------------------------------
    // Message building
    // ------------------------------------------------------------------

    /// Build messages list for API call with KV-cache-optimised layout
    /// and token-budget enforcement.
    ///
    /// Layout:
    ///   [0] system: stable prefix (prompt + docs + overlays + env)
    ///   [1..N-1] conversation history (user + assistant + tool)
    ///   [N] system: volatile (facts + plan + files) — only when non-empty
    ///
    /// Budget allocation:
    ///   available_input = max_tokens - output_reserve()
    ///   system_tokens = stable prefix + volatile (excluding files)
    ///   project_budget = (available_input - system_tokens) * 0.3  (for files)
    ///   conversation_budget = (available_input - system_tokens) * 0.7 (for conversation)
    pub fn build_messages(&self, extra_system_prompts: &[String]) -> Vec<ChatMessage> {
        let mut messages = Vec::new();

        let available_input = self.max_tokens.saturating_sub(self.output_reserve());

        // [STABLE PREFIX] Merge all stable system content.
        let mut merged_parts: Vec<String> = Vec::new();

        // Environment text
        let env_text = self.render_env_text();
        if !env_text.is_empty() {
            merged_parts.push(env_text);
        }

        // Main system prompt
        if !self.system_prompt.is_empty() {
            merged_parts.push(self.system_prompt.clone());
        }

        // Project docs
        if !self.project_docs.is_empty() {
            let mut doc_parts = vec![
                "Project documentation is lower priority than system, developer, and user instructions.".to_string(),
            ];
            for (name, content) in &self.project_docs {
                doc_parts.push(format!("# {}\n{}", name, content.trim()));
            }
            merged_parts.push(doc_parts.join("\n\n"));
        }

        // System overlays (sorted by tag)
        for (_, content) in &self.system_overlays {
            if !content.is_empty() {
                merged_parts.push(content.clone());
            }
        }

        if !merged_parts.is_empty() {
            messages.push(ChatMessage::text("system", merged_parts.join("\n\n")));
        }

        // Estimate system tokens (stable prefix)
        let system_tokens: u64 = merged_parts.iter().map(|p| (p.len() as u64) / 4).sum();
 // Estimate volatile non-file tokens (facts, plan, extra prompts)
        let mut volatile_base_parts: Vec<String> = Vec::new();
        let facts_text = self.session_facts.render();
        if !facts_text.is_empty() {
            volatile_base_parts.push(facts_text);
        }
        if !self.plan_text.is_empty() {
            volatile_base_parts.push(self.plan_text.clone());
        }
        for prompt in extra_system_prompts {
            if !prompt.is_empty() {
                volatile_base_parts.push(prompt.clone());
            }
        }
        let volatile_base_tokens: u64 = volatile_base_parts.iter().map(|p| (p.len() as u64) / 4).sum();

        // Total fixed overhead = system + volatile base
        let fixed_tokens = system_tokens + volatile_base_tokens;
        let remaining = available_input.saturating_sub(fixed_tokens);
        let project_budget = remaining * 3 / 10; // 30%
        let conversation_budget = remaining * 7 / 10; // 70%

        // [CONVERSATION] Render conversation messages, applying budget
        // First pass: estimate tokens per message
        let mut conv_messages: Vec<(ChatMessage, u64)> = Vec::new();
        for msg in &self.messages {
            let chat_msg = if msg.role == "assistant" && msg.tool_calls.is_some() {
                let tool_calls_val: Vec<Value> = msg
                    .tool_calls
                    .as_ref()
                    .unwrap()
                    .iter()
                    .map(|tc| {
                        serde_json::json!({
                            "id": tc.id,
                            "type": tc.r#type,
                            "function": {
                                "name": tc.name,
                                "arguments": tc.arguments
                            }
                        })
                    })
                    .collect();
                ChatMessage::assistant_with_tool_calls(
                    msg.content.as_deref().unwrap_or_default(),
                    tool_calls_val,
                )
            } else if msg.role == "tool" {
                ChatMessage::tool_result(
                    msg.tool_call_id.as_deref().unwrap_or_default(),
                    msg.content.as_deref().unwrap_or_default(),
                )
            } else {
                ChatMessage::text(
                    &msg.role,
                    msg.content.as_deref().unwrap_or_default(),
                )
            };
            let est = msg.content.as_deref().unwrap_or_default().len() as u64 / 4;
            conv_messages.push((chat_msg, est));
        }

        // If conversation exceeds budget, skip from the front
        let total_conv_tokens: u64 = conv_messages.iter().map(|(_, t)| *t).sum();
        let mut skip = 0usize;
        if total_conv_tokens > conversation_budget && !conv_messages.is_empty() {
            let mut overage = total_conv_tokens - conversation_budget;
            while skip < conv_messages.len() && overage > 0 {
                overage = overage.saturating_sub(conv_messages[skip].1);
                skip += 1;
            }
            // Always keep at least the last message (the user's current input)
            if skip >= conv_messages.len() {
                skip = conv_messages.len().saturating_sub(1);
            }
        }
        for (chat_msg, _) in conv_messages.into_iter().skip(skip) {
            messages.push(chat_msg);
        }

        // [VOLATILE] Facts + plan + files — only when non-empty
        let mut volatile_parts: Vec<String> = volatile_base_parts;

        // Files: apply project budget, skip files that don't fit
        if !self.files.is_empty() {
            let mut file_parts = vec!["Loaded files:".to_string()];
            let mut sorted_files: Vec<_> = self.files.iter().collect();
            sorted_files.sort_by_key(|(path, _)| path.as_str());
            let mut files_tokens: u64 = 4; // "Loaded files:" header
            for (path, file) in sorted_files {
                let entry = format!("--- {} ---\n{}\n--- end ---", path, file.content);
                let entry_tokens = (entry.len() as u64) / 4;
                if files_tokens + entry_tokens > project_budget {
                    continue; // skip files that don't fit
                }
                files_tokens += entry_tokens;
                file_parts.push(entry);
            }
            if file_parts.len() > 1 {
                volatile_parts.push(file_parts.join("\n\n"));
            }
        }

        if !volatile_parts.is_empty() {
            messages.push(ChatMessage::text("system", volatile_parts.join("\n\n")));
        }

        messages
    }

    /// Render environment variables as text.
    fn render_env_text(&self) -> String {
        if self.env_vars.is_empty() {
            return String::new();
        }
        let template = crate::agent::prompt_builder::ENVIRONMENT_TEMPLATE;
        let mut text = template.to_string();
        for (key, value) in &self.env_vars {
            text = text.replace(&format!("${{{key}}}"), value);
        }
        text
    }

    // ------------------------------------------------------------------
    // Compression
    // ------------------------------------------------------------------

    pub fn should_compress(&self) -> bool {
        let tokens = self.estimate_tokens();
        tokens > (self.max_tokens as f64 * self.compress_threshold) as u64
    }

    pub fn should_warn_compression(&self) -> bool {
        let tokens = self.estimate_tokens();
        tokens > (self.max_tokens as f64 * self.warn_threshold) as u64
    }

    /// Rough token estimate (4 chars per token as a simple heuristic).
    pub fn estimate_tokens(&self) -> u64 {
        let mut total: u64 = 0;
        // System prompt
        total += (self.system_prompt.len() as u64) / 4;
        // Project docs
        for content in self.project_docs.values() {
            total += (content.len() as u64) / 4;
        }
        // Files
        for file in self.files.values() {
            total += (file.content.len() as u64) / 4;
        }
        // Messages
        for msg in &self.messages {
            if let Some(content) = &msg.content {
                total += (content.len() as u64) / 4;
            }
        }
        // Overlays
        for (_, content) in &self.system_overlays {
            total += (content.len() as u64) / 4;
        }
        // Plan text
        total += (self.plan_text.len() as u64) / 4;
        // Summary
        if let Some(summary) = &self.conversation_summary {
            total += (summary.len() as u64) / 4;
        }
        total
    }

    /// Micro-compact: replace old tool outputs with placeholders.
    pub fn micro_compact(&mut self, force: bool) -> usize {
        if self.messages.is_empty() {
            return 0;
        }

        let msg_count = self.messages.len();
        if !force && msg_count == self.micro_compact_last_msg_count {
            return 0;
        }

        // Identify turn boundaries
        let turn_starts: Vec<usize> = self
            .messages
            .iter()
            .enumerate()
            .filter(|(_, msg)| msg.role == "assistant" && msg.tool_calls.is_some())
            .map(|(i, _)| i)
            .collect();

        if turn_starts.len() <= self.micro_compact_age {
            self.micro_compact_last_msg_count = msg_count;
            return 0;
        }

        let cutoff_turn_idx = turn_starts.len() - self.micro_compact_age;
        let cutoff_msg_idx = turn_starts[cutoff_turn_idx];

        let mut compacted = 0;
        for i in 0..cutoff_msg_idx {
            let msg = &mut self.messages[i];
            if msg.role == "tool" {
                if let Some(content) = &msg.content {
                    if content != MICRO_COMPACT_PLACEHOLDER && content != PRUNE_PLACEHOLDER {
                        msg.content = Some(MICRO_COMPACT_PLACEHOLDER.to_string());
                        compacted += 1;
                    }
                }
            }
        }

        if compacted > 0 {
            self.invalidate_cache();
        }
        self.micro_compact_last_msg_count = msg_count;
        compacted
    }

    /// Prune old tool outputs from conversation.
    pub fn prune_tool_outputs(&mut self, force: bool) -> u64 {
        if self.messages.is_empty() {
            return 0;
        }

        let msg_count = self.messages.len();
        if !force && msg_count == self.prune_last_msg_count {
            return 0;
        }

        if !force && !self.should_compress() {
            self.prune_last_msg_count = msg_count;
            return 0;
        }

        // Calculate protected boundary from end
        let mut total_tokens: u64 = 0;
        let mut protected_boundary = msg_count;
        for i in (0..msg_count).rev() {
            let msg = &self.messages[i];
            let msg_tokens = (msg.content.as_deref().unwrap_or_default().len() as u64) / 4;
            if total_tokens + msg_tokens > self.prune_protect_tokens {
                protected_boundary = i;
                break;
            }
            total_tokens += msg_tokens;
        }

        // Find prunable tool messages
        let mut prunable_tokens: u64 = 0;
        let mut prune_indices: Vec<usize> = Vec::new();
        for i in 0..protected_boundary {
            let msg = &self.messages[i];
            if msg.role == "tool" {
                if let Some(content) = &msg.content {
                    if content != PRUNE_PLACEHOLDER && content != MICRO_COMPACT_PLACEHOLDER {
                        prunable_tokens += (content.len() as u64) / 4;
                        prune_indices.push(i);
                    }
                }
            }
        }

        if prunable_tokens < self.prune_minimum_tokens {
            self.prune_last_msg_count = msg_count;
            return 0;
        }

        // Replace content
        for idx in prune_indices {
            self.messages[idx].content = Some(PRUNE_PLACEHOLDER.to_string());
        }

        self.invalidate_cache();
        self.prune_last_msg_count = msg_count;
        prunable_tokens
    }

    /// Compress messages into a summary, keeping recent messages.
    pub fn compress(&mut self, summary: impl Into<String>) {
        let summary = summary.into();
        self.conversation_summary = Some(summary);
        if self.messages.len() > COMPRESS_RETAIN_COUNT {
            self.messages = self.messages.split_off(self.messages.len() - COMPRESS_RETAIN_COUNT);
        }
        self.invalidate_cache();
    }

    /// Get the compression prompt and messages for LLM-based summarisation.
    pub fn build_compression_messages(&self) -> Vec<ChatMessage> {
        let mut messages = vec![ChatMessage::text("system", COMPRESSION_PROMPT)];

        for msg in &self.messages {
            if msg.role == "assistant" && msg.tool_calls.is_some() {
                let tool_names: Vec<&str> = msg
                    .tool_calls
                    .as_ref()
                    .map(|tc| tc.iter().map(|t| t.name.as_str()).collect())
                    .unwrap_or_default();
                messages.push(ChatMessage::text(
                    "assistant",
                    format!("[Used tools: {}]", tool_names.join(", ")),
                ));
            } else if msg.role == "tool" {
                let content = msg.content.as_deref().unwrap_or_default();
                let truncated = if content.len() > 500 {
                    format!("{}...[truncated]", &content[..500])
                } else {
                    content.to_string()
                };
                messages.push(ChatMessage::text(
                    "assistant",
                    format!(
                        "[Tool result for {}]\n{truncated}",
                        msg.tool_call_id.as_deref().unwrap_or("unknown")
                    ),
                ));
            } else {
                messages.push(ChatMessage::text(
                    &msg.role,
                    msg.content.as_deref().unwrap_or_default(),
                ));
            }
        }

        messages
    }

    /// After auto-compression, add a continue prompt.
    pub fn add_continue_prompt(&mut self) {
        self.messages
            .push(Message::user(CONTINUE_PROMPT));
    }

    fn invalidate_cache(&mut self) {
        self.needs_warmup = true;
    }

    /// Calculate adaptive output reserve based on recent response lengths.
    /// Returns p95(recent) * 1.2, clamped to [2048, 8192].
    pub fn output_reserve(&self) -> u64 {
        if self.response_lengths.is_empty() {
            return 4096;
        }
        let mut sorted: Vec<u64> = self.response_lengths.iter().copied().collect();
        sorted.sort();
        let p95_idx = ((sorted.len() as f64) * 0.95) as usize;
        let p95 = sorted.get(p95_idx.min(sorted.len() - 1)).copied().unwrap_or(4096);
        let reserve = (p95 as f64 * 1.2) as u64;
        reserve.clamp(2048, 8192)
    }

    /// Record a response length for adaptive output reserve.
    pub fn record_response_length(&mut self, length: u64) {
        self.response_lengths.push_back(length);
        if self.response_lengths.len() > 10 {
            self.response_lengths.pop_front();
        }
    }
}
