//! Skill tool for inspecting and activating skills.

use std::sync::{Arc, Mutex};

use anyhow::Result;
use async_trait::async_trait;
use serde_json::{Value, json};

use crate::tools::skills::SkillLoader;
use crate::tools::Tool;

/// Tool for inspecting or activating specialized agent skills.
///
/// Mirrors the Python CodeFlow SkillTool: progressive disclosure via
/// action='describe', then action='activate' to load/run the skill.
pub struct SkillTool {
    loader: Arc<Mutex<SkillLoader>>,
}

impl SkillTool {
    pub fn new(loader: SkillLoader) -> Self {
        Self {
            loader: Arc::new(Mutex::new(loader)),
        }
    }

    pub fn shared_loader(&self) -> Arc<Mutex<SkillLoader>> {
        self.loader.clone()
    }
}

#[async_trait]
impl Tool for SkillTool {
    fn name(&self) -> &str {
        "Skill"
    }

    fn description(&self) -> &str {
        "Inspect or activate a specialized agent skill. Call without action first to read a short summary; call with action='activate' only when the skill is needed for the current task."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "The name of the skill to inspect or activate"
                },
                "input_text": {
                    "type": "string",
                    "description": "Optional: The task or context to pass when activating the skill"
                },
                "action": {
                    "type": "string",
                    "description": "Use 'describe' first for progressive disclosure; use 'activate' to load or run the skill"
                }
            },
            "required": ["name"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let name = args
            .get("name")
            .and_then(Value::as_str)
            .unwrap_or_default();

        if name.is_empty() {
            return Ok("Error: name is required".to_string());
        }

        let action = args
            .get("action")
            .and_then(Value::as_str)
            .unwrap_or("describe")
            .to_ascii_lowercase();

        let input_text = args
            .get("input_text")
            .and_then(Value::as_str)
            .unwrap_or_default();

        let loader = self.loader.lock().unwrap_or_else(|e| e.into_inner());

        // First try exact name match, then keyword match
        let skill = match loader.get(name) {
            Some(skill) => Some(skill),
            None => {
                // Try keyword matching against name and input_text
                let search_text = if input_text.is_empty() {
                    name.to_string()
                } else {
                    format!("{name} {input_text}")
                };
                loader.find_by_keyword(&search_text)
            }
        };

        let Some(skill) = skill else {
            return Ok(format!("Error: Skill '{name}' not found"));
        };
        let skill_name = skill.name.clone();

        match action.as_str() {
            "activate" => {
                let desc = &skill.config.description;
                let activation_msg = format!("Skill Activated: `{skill_name}`\n\n> {desc}\n\n");

                // If skill is configured as subagent, note that runtime support is needed
                if skill.config.as_subagent {
                    return Ok(format!(
                        "{activation_msg}This skill is configured to run as a subagent. \
                         Full subagent execution requires the runtime layer."
                    ));
                }

                // For inline skills, inject the skill instructions into context
                // by returning them as the tool result
                let instructions = skill.get_system_prompt(input_text);
                Ok(format!(
                    "{activation_msg}Specialized instructions have been added to the system context.\n\n---\n{instructions}"
                ))
            }
            _ => {
                // describe
                let desc = &skill.config.description;
                Ok(format!(
                    "Skill available: `{skill_name}`\n\n> {}\n\nTo use this skill for the current task, call Skill again with action='activate'.",
                    if desc.is_empty() { "No description available." } else { desc.as_str() }
                ))
            }
        }
    }
}
