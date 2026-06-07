//! Skills system - plugin mechanism for CodeFlow.

use std::fs;
use std::path::{Path, PathBuf};

use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};

/// Configuration for a skill, parsed from SKILL.md frontmatter.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct SkillConfig {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub description: String,
    #[serde(default)]
    pub as_subagent: bool,
    #[serde(default)]
    pub keywords: Vec<String>,
    #[serde(default)]
    pub allowed_tools: Option<Vec<String>>,
    #[serde(default)]
    pub model: Option<String>,
    #[serde(default)]
    pub timeout: Option<f64>,
    #[serde(default)]
    pub max_turns: Option<u64>,
}

/// A loaded skill.
#[derive(Debug, Clone)]
pub struct Skill {
    pub name: String,
    pub path: PathBuf,
    pub config: SkillConfig,
    pub instructions: String,
}

impl Skill {
    /// Get the system prompt for this skill.
    pub fn get_system_prompt(&self, input: &str) -> String {
        if self.instructions.is_empty() {
            format!("You are executing skill: {}.\n\nTask: {input}", self.name)
        } else {
            let input_section = if input.is_empty() {
                String::new()
            } else {
                format!("\n\n---\nInput: {input}")
            };
            format!("{}{input_section}", self.instructions)
        }
    }
}

/// Skill loader that discovers and loads skills from various directories.
#[derive(Debug, Clone, Default)]
pub struct SkillLoader {
    pub skills: Vec<Skill>,
}

impl SkillLoader {
    pub fn new() -> Self {
        Self::default()
    }

    /// Load skills from all standard directories.
    pub fn load_all(&mut self) {
        self.skills.clear();

        // Global skill dirs
        if let Some(home) = dirs::home_dir() {
            self.load_from_dir(home.join(".codeflow").join("skills"));
            self.load_from_dir(home.join(".agent").join("skills"));
        }

        // Project skill dir
        if let Ok(cwd) = std::env::current_dir() {
            self.load_from_dir(cwd.join(".codeflow").join("skills"));
        }
    }

    /// Load skills from a specific directory.
    pub fn load_from_dir(&mut self, dir: PathBuf) {
        if !dir.is_dir() {
            return;
        }
        let Ok(entries) = fs::read_dir(&dir) else {
            return;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            if !path.is_dir() {
                continue;
            }
            let skill_file = path.join("SKILL.md");
            if skill_file.is_file() {
                if let Ok(skill) = load_skill(&path) {
                    // Avoid duplicate names
                    if !self.skills.iter().any(|s| s.name == skill.name) {
                        self.skills.push(skill);
                    }
                }
            }
        }
    }

    pub fn get(&self, name: &str) -> Option<&Skill> {
        self.skills.iter().find(|s| s.name == name)
    }

    pub fn list_names(&self) -> Vec<String> {
        self.skills.iter().map(|s| s.name.clone()).collect()
    }

    pub fn list_descriptions(&self) -> Vec<(String, String)> {
        self.skills
            .iter()
            .map(|s| (s.name.clone(), s.config.description.clone()))
            .collect()
    }

    /// Find a skill whose keywords match the given text (case-insensitive).
    pub fn find_by_keyword(&self, text: &str) -> Option<&Skill> {
        let text_lower = text.to_ascii_lowercase();
        self.skills.iter().find(|s| {
            s.config
                .keywords
                .iter()
                .any(|kw| text_lower.contains(&kw.to_ascii_lowercase()))
        })
    }
}

/// Load a skill from a directory containing SKILL.md.
fn load_skill(dir: &Path) -> Result<Skill> {
    let skill_file = dir.join("SKILL.md");
    let content = fs::read_to_string(&skill_file)
        .with_context(|| format!("Unable to read skill file {}", skill_file.display()))?;

    let name = dir
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or_default()
        .to_string();

    let (config, instructions) = parse_skill_markdown(&content);

    Ok(Skill {
        name: if config.name.is_empty() {
            name
        } else {
            config.name.clone()
        },
        path: dir.to_path_buf(),
        config,
        instructions,
    })
}

/// Parse SKILL.md with optional YAML frontmatter.
fn parse_skill_markdown(content: &str) -> (SkillConfig, String) {
    let content = content.trim_start();
    if let Some(rest) = content.strip_prefix("---") {
        if let Some(end_idx) = rest.find("\n---") {
            let frontmatter = &rest[..end_idx];
            let body = rest[end_idx + 4..].trim();
            let config = serde_yaml::from_str::<SkillConfig>(frontmatter)
                .unwrap_or_default();
            return (config, body.to_string());
        }
    }
    (SkillConfig::default(), content.to_string())
}
