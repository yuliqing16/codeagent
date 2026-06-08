//! Skill loader and registry

use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

use crate::config::{get_global_config_dir, get_project_config_dir};
use crate::skills::base::{Skill, SkillConfig, TriggerType};

/// Loads and manages skills from directories
pub struct SkillLoader {
    skills: HashMap<String, Skill>,
    search_paths: Vec<PathBuf>,
}

impl Default for SkillLoader {
    fn default() -> Self {
        Self::new()
    }
}

impl SkillLoader {
    pub fn new() -> Self {
        let mut loader = Self {
            skills: HashMap::new(),
            search_paths: Vec::new(),
        };
        loader.init_search_paths();
        loader
    }

    fn init_search_paths(&mut self) {
        // Global skills: ~/.codeflow/skills/
        let global_dir = get_global_config_dir().join("skills");
        if !self.search_paths.contains(&global_dir) {
            self.search_paths.push(global_dir);
        }

        // Global skills: ~/.agent/skills/
        let agent_dir = dirs::home_dir()
            .map(|h| h.join(".agent").join("skills"))
            .unwrap_or_else(|| PathBuf::from(".agent/skills"));
        if !self.search_paths.contains(&agent_dir) {
            self.search_paths.push(agent_dir);
        }

        // Project skills: ./.codeflow/skills/
        let project_dir = get_project_config_dir().join("skills");
        if !self.search_paths.contains(&project_dir) {
            self.search_paths.push(project_dir);
        }
    }

    /// Add a custom search path
    pub fn add_search_path(&mut self, path: PathBuf) {
        if !self.search_paths.contains(&path) {
            self.search_paths.push(path);
        }
    }

    /// Load all skills from search paths
    pub fn load_all(&mut self) -> &HashMap<String, Skill> {
        for search_path in &self.search_paths.clone() {
            if search_path.exists() {
                self.load_from_directory(search_path);
            }
        }
        &self.skills
    }

    fn load_from_directory(&mut self, directory: &Path) {
        if !directory.is_dir() {
            return;
        }
        if let Ok(entries) = fs::read_dir(directory) {
            for entry in entries.flatten() {
                let skill_dir = entry.path();
                if skill_dir.is_dir() {
                    let md_path = skill_dir.join("SKILL.md");
                    if md_path.exists() {
                        if let Some(skill) = load_skill_from_markdown(&md_path) {
                            self.skills.insert(skill.name().to_string(), skill);
                        }
                    }
                }
            }
        }
    }

    /// Get a skill by name
    pub fn get(&self, name: &str) -> Option<&Skill> {
        self.skills.get(name)
    }

    /// List all loaded skill names
    pub fn list_names(&self) -> Vec<String> {
        self.skills.keys().cloned().collect()
    }

    /// Find a skill that matches the trigger text
    pub fn find_matching_skill(&self, text: &str) -> Option<&Skill> {
        self.skills.values().find(|skill| skill.matches_trigger(text))
    }

    /// Reload all skills
    pub fn reload(&mut self) {
        self.skills.clear();
        self.load_all();
    }

    /// Get all skills
    pub fn skills(&self) -> &HashMap<String, Skill> {
        &self.skills
    }
}

/// Load a skill from a SKILL.md file with YAML frontmatter.
///
/// Expected format:
/// ```markdown
/// ---
/// name: skill-name
/// description: What it does
/// trigger:
///   type: keyword
///   keywords: [kw1, kw2]
/// ---
///
/// Skill prompt content goes here...
/// ```
pub fn load_skill_from_markdown(md_path: &Path) -> Option<Skill> {
    if !md_path.exists() {
        return None;
    }

    let content = fs::read_to_string(md_path).ok()?;
    
    if !content.starts_with("---") {
        return None;
    }

    let parts: Vec<&str> = content.splitn(3, "---").collect();
    if parts.len() < 3 {
        return None;
    }

    let frontmatter_text = parts[1].trim();
    let prompt = parts[2].trim().to_string();

    // Parse YAML frontmatter
    let frontmatter: serde_yaml::Value = serde_yaml::from_str(frontmatter_text).ok()?;
    let frontmatter_obj = frontmatter.as_mapping()?;

    let trigger_data = frontmatter_obj.get(&serde_yaml::Value::String("trigger".to_string()));
    
    let trigger_type = if let Some(trigger) = trigger_data.and_then(|v| v.as_mapping()) {
        let type_str = trigger
            .get(&serde_yaml::Value::String("type".to_string()))
            .and_then(|v| v.as_str())
            .unwrap_or("manual");
        TriggerType::from_str(type_str)
    } else {
        TriggerType::Manual
    };

    let trigger_keywords = trigger_data
        .and_then(|v| v.as_mapping())
        .and_then(|t| t.get(&serde_yaml::Value::String("keywords".to_string())))
        .and_then(|v| v.as_sequence())
        .map(|seq| {
            seq.iter()
                .filter_map(|v| v.as_str().map(String::from))
                .collect()
        })
        .unwrap_or_default();

    let allowed_tools = frontmatter_obj
        .get(&serde_yaml::Value::String("allowed_tools".to_string()))
        .and_then(|v| v.as_sequence())
        .map(|seq| {
            seq.iter()
                .filter_map(|v| v.as_str().map(String::from))
                .collect()
        })
        .unwrap_or_default();

    let config = SkillConfig {
        name: frontmatter_obj
            .get(&serde_yaml::Value::String("name".to_string()))
            .and_then(|v| v.as_str())
            .unwrap_or_else(|| md_path.parent()?.file_name()?.to_str().unwrap_or("unknown"))
            .to_string(),
        description: frontmatter_obj
            .get(&serde_yaml::Value::String("description".to_string()))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string(),
        version: frontmatter_obj
            .get(&serde_yaml::Value::String("version".to_string()))
            .and_then(|v| v.as_str())
            .unwrap_or("1.0.0")
            .to_string(),
        author: frontmatter_obj
            .get(&serde_yaml::Value::String("author".to_string()))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string(),
        trigger_type,
        trigger_keywords,
        allowed_tools,
        as_subagent: frontmatter_obj
            .get(&serde_yaml::Value::String("as_subagent".to_string()))
            .and_then(|v| v.as_bool())
            .unwrap_or(false),
        max_turns: frontmatter_obj
            .get(&serde_yaml::Value::String("max_turns".to_string()))
            .and_then(|v| v.as_i64())
            .map(|v| v as i32)
            .unwrap_or(10),
        timeout: frontmatter_obj
            .get(&serde_yaml::Value::String("timeout".to_string()))
            .and_then(|v| v.as_i64())
            .map(|v| v as i32)
            .unwrap_or(300),
    };

    Some(Skill::new(config, prompt, md_path.parent()?.to_path_buf()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use tempfile::TempDir;

    #[test]
    fn test_load_skill_from_markdown() {
        let temp_dir = TempDir::new().unwrap();
        let skill_dir = temp_dir.path().join("test_skill");
        fs::create_dir(&skill_dir).unwrap();
        
        let skill_md = skill_dir.join("SKILL.md");
        let content = r#"---
name: test-skill
description: A test skill
version: 1.0.0
trigger:
  type: keyword
  keywords: [test, example]
allowed_tools: [Read, Write]
as_subagent: false
max_turns: 5
timeout: 60
---

This is the skill prompt template.
Use {input} and {skill_path} variables.
"#;
        fs::write(&skill_md, content).unwrap();

        let skill = load_skill_from_markdown(&skill_md).unwrap();
        assert_eq!(skill.name(), "test-skill");
        assert_eq!(skill.description(), "A test skill");
        assert_eq!(skill.config.version, "1.0.0");
        assert_eq!(skill.config.trigger_type, TriggerType::Keyword);
        assert!(skill.config.trigger_keywords.contains(&"test".to_string()));
        assert!(skill.config.trigger_keywords.contains(&"example".to_string()));
        assert!(skill.config.allowed_tools.contains(&"Read".to_string()));
        assert!(!skill.config.as_subagent);
        assert_eq!(skill.config.max_turns, 5);
        assert_eq!(skill.config.timeout, 60);
    }

    #[test]
    fn test_skill_loader() {
        let temp_dir = TempDir::new().unwrap();
        let skills_dir = temp_dir.path().join("skills");
        fs::create_dir(&skills_dir).unwrap();
        
        let skill_dir = skills_dir.join("loader_test");
        fs::create_dir(&skill_dir).unwrap();
        
        let skill_md = skill_dir.join("SKILL.md");
        let content = r#"---
name: loader-test
description: Test skill for loader
trigger:
  type: auto
---

Test prompt.
"#;
        fs::write(&skill_md, content).unwrap();

        let mut loader = SkillLoader::new();
        loader.add_search_path(skills_dir);
        loader.load_all();

        assert!(loader.get("loader-test").is_some());
        assert!(loader.list_names().contains(&"loader-test".to_string()));
        assert!(loader.find_matching_skill("any text").is_some());
    }
}
