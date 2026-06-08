//! Skill plugin system

pub mod base;
pub mod loader;

pub use base::{Skill, SkillConfig, TriggerType};
pub use loader::{SkillLoader, load_skill_from_markdown};
