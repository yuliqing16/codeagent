//! Skill configuration and base types

use std::path::PathBuf;

/// Configuration for a skill
#[derive(Debug, Clone)]
pub struct SkillConfig {
    pub name: String,
    pub description: String,
    pub version: String,
    pub author: String,
    pub trigger_type: TriggerType,
    pub trigger_keywords: Vec<String>,
    pub allowed_tools: Vec<String>,
    pub as_subagent: bool,
    pub max_turns: i32,
    pub timeout: i32,
}

impl Default for SkillConfig {
    fn default() -> Self {
        Self {
            name: String::new(),
            description: String::new(),
            version: "1.0.0".to_string(),
            author: String::new(),
            trigger_type: TriggerType::Manual,
            trigger_keywords: Vec::new(),
            allowed_tools: Vec::new(),
            as_subagent: false,
            max_turns: 10,
            timeout: 300,
        }
    }
}

/// Trigger type for skills
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TriggerType {
    /// Only activated manually via /skill command or Skill tool
    Manual,
    /// Activated when user input contains keywords
    Keyword,
    /// Always matches (Agent decides whether to use)
    Auto,
}

impl Default for TriggerType {
    fn default() -> Self {
        TriggerType::Manual
    }
}

impl TriggerType {
    pub fn from_str(s: &str) -> Self {
        match s.to_lowercase().as_str() {
            "keyword" => TriggerType::Keyword,
            "auto" => TriggerType::Auto,
            _ => TriggerType::Manual,
        }
    }

    pub fn as_str(&self) -> &'static str {
        match self {
            TriggerType::Manual => "manual",
            TriggerType::Keyword => "keyword",
            TriggerType::Auto => "auto",
        }
    }
}

/// A loaded skill
#[derive(Debug, Clone)]
pub struct Skill {
    pub config: SkillConfig,
    pub prompt: String,
    pub path: PathBuf,
}

impl Skill {
    pub fn new(config: SkillConfig, prompt: String, path: PathBuf) -> Self {
        Self { config, prompt, path }
    }

    pub fn name(&self) -> &str {
        &self.config.name
    }

    pub fn description(&self) -> &str {
        &self.config.description
    }

    /// Render the prompt template with context.
    /// Automatically injects `skill_path` (absolute path of the skill directory)
    /// so that prompts can reference scripts and resources co-located with the skill.
    pub fn get_system_prompt(&self, context: Option<&std::collections::HashMap<String, String>>) -> String {
        let mut ctx = std::collections::HashMap::new();
        
        // Always provide skill_path so prompts can reference skill-local files
        ctx.insert("skill_path".to_string(), self.path.to_string_lossy().to_string());
        
        // Merge provided context
        if let Some(provided) = context {
            for (k, v) in provided {
                ctx.insert(k.clone(), v.clone());
            }
        }

        // Simple template replacement
        let mut result = self.prompt.clone();
        for (key, value) in &ctx {
            result = result.replace(&format!("{{{}}}", key), value);
        }
        result
    }

    /// Check if this skill matches the trigger text
    pub fn matches_trigger(&self, text: &str) -> bool {
        match self.config.trigger_type {
            TriggerType::Manual => false,
            TriggerType::Auto => true,
            TriggerType::Keyword => {
                let text_lower = text.to_lowercase();
                self.config.trigger_keywords.iter().any(|kw| {
                    text_lower.contains(&kw.to_lowercase())
                })
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_trigger_type_from_str() {
        assert_eq!(TriggerType::from_str("manual"), TriggerType::Manual);
        assert_eq!(TriggerType::from_str("keyword"), TriggerType::Keyword);
        assert_eq!(TriggerType::from_str("auto"), TriggerType::Auto);
        assert_eq!(TriggerType::from_str("unknown"), TriggerType::Manual);
    }

    #[test]
    fn test_skill_matches_trigger_manual() {
        let skill = Skill {
            config: SkillConfig {
                name: "test".to_string(),
                description: "Test skill".to_string(),
                trigger_type: TriggerType::Manual,
                ..Default::default()
            },
            prompt: "Test prompt".to_string(),
            path: PathBuf::from("/tmp/test"),
        };
        assert!(!skill.matches_trigger("anything"));
    }

    #[test]
    fn test_skill_matches_trigger_auto() {
        let skill = Skill {
            config: SkillConfig {
                name: "test".to_string(),
                description: "Test skill".to_string(),
                trigger_type: TriggerType::Auto,
                ..Default::default()
            },
            prompt: "Test prompt".to_string(),
            path: PathBuf::from("/tmp/test"),
        };
        assert!(skill.matches_trigger("anything"));
    }

    #[test]
    fn test_skill_matches_trigger_keyword() {
        let skill = Skill {
            config: SkillConfig {
                name: "test".to_string(),
                description: "Test skill".to_string(),
                trigger_type: TriggerType::Keyword,
                trigger_keywords: vec!["build".to_string(), "compile".to_string()],
                ..Default::default()
            },
            prompt: "Test prompt".to_string(),
            path: PathBuf::from("/tmp/test"),
        };
        assert!(skill.matches_trigger("please build the project"));
        assert!(skill.matches_trigger("need to compile code"));
        assert!(!skill.matches_trigger("just reading"));
    }

    #[test]
    fn test_get_system_prompt() {
        let skill = Skill {
            config: SkillConfig::default(),
            prompt: "Hello {input}, skill is at {skill_path}".to_string(),
            path: PathBuf::from("/skills/test"),
        };
        
        let mut ctx = std::collections::HashMap::new();
        ctx.insert("input".to_string(), "world".to_string());
        
        let result = skill.get_system_prompt(Some(&ctx));
        assert!(result.contains("Hello world"));
        assert!(result.contains("/skills/test"));
    }
}
