use std::fs;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use anyhow::{Context, Result};
use chrono::Local;
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::model::ChatMessage;

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct SessionMessage {
    pub role: String,
    pub content: String,
    #[serde(default)]
    pub timestamp: String,
    #[serde(default = "default_kind")]
    pub kind: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_calls: Option<Vec<Value>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_call_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reasoning_content: Option<String>,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct SessionFile {
    pub path: String,
    pub content: String,
    pub last_modified: f64,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct Session {
    pub id: String,
    pub created_at: String,
    pub updated_at: String,
    #[serde(default)]
    pub messages: Vec<SessionMessage>,
    #[serde(default)]
    pub files: Vec<SessionFile>,
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub summary: String,
    #[serde(default)]
    pub detailed_summary: String,
    #[serde(default)]
    pub cwd: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SessionMetadata {
    pub id: String,
    pub title: String,
    pub created_at: String,
    pub updated_at: String,
    pub model: String,
    pub message_count: usize,
    pub cwd: String,
}

pub struct SessionManager {
    history_dir: PathBuf,
    max_sessions: usize,
    current_session: Option<Session>,
    default_cwd: String,
}

pub type SharedSessionManager = Arc<Mutex<SessionManager>>;

impl SessionManager {
    pub fn new(history_dir: impl Into<PathBuf>, max_sessions: usize) -> Result<Self> {
        let history_dir = history_dir.into();
        fs::create_dir_all(&history_dir)
            .with_context(|| format!("Unable to create session history dir {}", history_dir.display()))?;
        Ok(Self {
            history_dir,
            max_sessions,
            current_session: None,
            default_cwd: String::new(),
        })
    }

    pub fn global(max_sessions: usize) -> Result<Self> {
        let home = dirs::home_dir().context("Unable to resolve home directory")?;
        Self::new(home.join(".codeflow").join("history"), max_sessions)
    }

    pub fn set_default_cwd(&mut self, cwd: impl Into<String>) {
        self.default_cwd = cwd.into();
    }

    pub fn create_session(&mut self, model: impl Into<String>, cwd: impl Into<String>) -> &Session {
        let now = now_iso();
        let session_id = now.replace(':', "-").replace('.', "-");
        let cwd = cwd.into();
        self.current_session = Some(Session {
            id: session_id,
            created_at: now.clone(),
            updated_at: now,
            messages: Vec::new(),
            files: Vec::new(),
            model: model.into(),
            title: String::new(),
            summary: String::new(),
            detailed_summary: String::new(),
            cwd: if cwd.is_empty() {
                self.default_cwd.clone()
            } else {
                cwd
            },
        });
        self.current_session.as_ref().expect("session just created")
    }

    pub fn current_session(&self) -> Option<&Session> {
        self.current_session.as_ref()
    }

    pub fn current_session_mut(&mut self) -> Option<&mut Session> {
        self.current_session.as_mut()
    }

    pub fn add_message(
        &mut self,
        role: impl Into<String>,
        content: impl Into<String>,
        kind: impl Into<String>,
        tool_calls: Option<Vec<Value>>,
        tool_call_id: Option<String>,
        reasoning_content: Option<String>,
    ) {
        if self.current_session.is_none() {
            self.create_session("", "");
        }
        if let Some(session) = self.current_session.as_mut() {
            session.messages.push(SessionMessage {
                role: role.into(),
                content: content.into(),
                timestamp: now_iso(),
                kind: kind.into(),
                tool_calls,
                tool_call_id,
                reasoning_content,
            });
        }
    }

    pub fn add_file(&mut self, path: impl Into<String>, content: impl Into<String>, last_modified: f64) {
        if self.current_session.is_none() {
            self.create_session("", "");
        }
        let path = path.into();
        let content = content.into();
        if let Some(session) = self.current_session.as_mut() {
            if let Some(existing) = session.files.iter_mut().find(|file| file.path == path) {
                existing.content = content;
                existing.last_modified = last_modified;
                return;
            }
            session.files.push(SessionFile {
                path,
                content,
                last_modified,
            });
        }
    }

    pub fn save_current(&mut self, title: Option<&str>) -> Result<()> {
        let Some(mut session) = self.current_session.clone() else {
            return Ok(());
        };
        self.save_session(&mut session, title)?;
        self.current_session = Some(session);
        Ok(())
    }

    pub fn save_session(&self, session: &mut Session, title: Option<&str>) -> Result<()> {
        if !validate_session_id(&session.id) {
            return Ok(());
        }
        session.updated_at = now_iso();
        if let Some(title) = title {
            if !title.is_empty() {
                session.title = title.to_string();
            }
        }
        if session.title.is_empty() {
            if let Some(user) = session.messages.iter().find(|message| message.role == "user") {
                session.title = truncate_title(&user.content);
            }
        }
        let path = self.history_dir.join(format!("{}.json", session.id));
        let content = serde_json::to_string_pretty(session)?;
        fs::write(&path, content).with_context(|| format!("Unable to save session {}", path.display()))?;
        Ok(())
    }

    pub fn load_session(&mut self, session_id: &str) -> Result<Option<Session>> {
        if !validate_session_id(session_id) {
            return Ok(None);
        }
        let path = self.history_dir.join(format!("{session_id}.json"));
        if !path.exists() {
            return Ok(None);
        }
        let content = fs::read_to_string(&path)
            .with_context(|| format!("Unable to read session {}", path.display()))?;
        let mut session: Session = serde_json::from_str(&content)
            .with_context(|| format!("Invalid session JSON {}", path.display()))?;
        if session.id.is_empty() {
            session.id = session_id.to_string();
        }
        self.current_session = Some(session.clone());
        Ok(Some(session))
    }

    pub fn list_sessions(&self) -> Result<Vec<SessionMetadata>> {
        let mut sessions = Vec::new();
        for entry in fs::read_dir(&self.history_dir)? {
            let entry = entry?;
            let path = entry.path();
            if path.extension().and_then(|ext| ext.to_str()) != Some("json") {
                continue;
            }
            if path.file_name().and_then(|name| name.to_str()).is_some_and(|name| name.starts_with("input_")) {
                continue;
            }
            let Ok(content) = fs::read_to_string(&path) else {
                continue;
            };
            let Ok(session) = serde_json::from_str::<Session>(&content) else {
                continue;
            };
            sessions.push(SessionMetadata {
                id: session.id,
                title: if session.title.is_empty() {
                    "Untitled".to_string()
                } else {
                    session.title
                },
                created_at: session.created_at,
                updated_at: session.updated_at,
                model: session.model,
                message_count: session.messages.len(),
                cwd: session.cwd,
            });
        }
        sessions.sort_by(|left, right| right.updated_at.cmp(&left.updated_at));
        sessions.truncate(self.max_sessions);
        Ok(sessions)
    }

    pub fn find_last_session_for_cwd(&self, cwd: &str) -> Result<Option<String>> {
        let mut best: Option<SessionMetadata> = None;
        for session in self.list_sessions()? {
            if session.cwd != cwd {
                continue;
            }
            if best
                .as_ref()
                .is_none_or(|current| session.updated_at > current.updated_at)
            {
                best = Some(session);
            }
        }
        Ok(best.map(|session| session.id))
    }
}

impl Session {
    pub fn chat_messages(&self) -> Vec<ChatMessage> {
        self.messages
            .iter()
            .filter(|message| message.kind == "chat")
            .map(SessionMessage::to_chat_message)
            .collect()
    }
}

impl SessionMessage {
    pub fn to_chat_message(&self) -> ChatMessage {
        ChatMessage {
            role: self.role.clone(),
            content: Value::String(self.content.clone()),
            tool_call_id: self.tool_call_id.clone(),
            tool_calls: self.tool_calls.clone(),
        }
    }
}

pub fn default_history_dir() -> Result<PathBuf> {
    Ok(dirs::home_dir()
        .context("Unable to resolve home directory")?
        .join(".codeflow")
        .join("history"))
}

fn validate_session_id(session_id: &str) -> bool {
    !session_id.is_empty()
        && !session_id.contains('/')
        && !session_id.contains('\\')
        && !session_id.contains("..")
}

fn truncate_title(content: &str) -> String {
    let mut title: String = content.chars().take(50).collect();
    if content.chars().count() > 50 {
        title.push_str("...");
    }
    title
}

fn now_iso() -> String {
    Local::now().to_rfc3339_opts(chrono::SecondsFormat::Micros, false)
}

fn default_kind() -> String {
    "chat".to_string()
}

#[allow(dead_code)]
fn _is_session_file(path: &Path) -> bool {
    path.extension().and_then(|ext| ext.to_str()) == Some("json")
}
