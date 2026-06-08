//! Path management for configuration files

use std::path::{Path, PathBuf};

/// Get global configuration directory (~/.codeflow)
pub fn get_global_config_dir() -> PathBuf {
    dirs::home_dir()
        .map(|h| h.join(".codeflow"))
        .unwrap_or_else(|| PathBuf::from(".codeflow"))
}

/// Get global config.yaml path
pub fn get_global_config_path() -> PathBuf {
    get_global_config_dir().join("config.yaml")
}

/// Get project-level configuration directory (./.codeflow)
pub fn get_project_config_dir() -> PathBuf {
    std::env::current_dir()
        .unwrap_or_else(|_| PathBuf::from("."))
        .join(".codeflow")
}

/// Get project config.yaml path
pub fn get_project_config_path() -> PathBuf {
    get_project_config_dir().join("config.yaml")
}

/// Get skills directory
pub fn get_skills_dir(global_scope: bool) -> PathBuf {
    let base = if global_scope {
        get_global_config_dir()
    } else {
        get_project_config_dir()
    };
    base.join("skills")
}

/// Get input history directory (~/.codeflow/history/)
pub fn get_input_history_dir() -> PathBuf {
    get_global_config_dir().join("history")
}

/// Get commands directory for global scope
pub fn get_global_commands_dir() -> PathBuf {
    get_global_config_dir().join("commands")
}

/// Get commands directory for project scope
pub fn get_project_commands_dir() -> PathBuf {
    get_project_config_dir().join("commands")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_global_config_dir() {
        let dir = get_global_config_dir();
        assert!(dir.ends_with(".codeflow"));
    }

    #[test]
    fn test_global_config_path() {
        let path = get_global_config_path();
        assert!(path.ends_with("config.yaml"));
    }

    #[test]
    fn test_project_config_dir() {
        let dir = get_project_config_dir();
        assert!(dir.ends_with(".codeflow"));
    }

    #[test]
    fn test_project_config_path() {
        let path = get_project_config_path();
        assert!(path.ends_with("config.yaml"));
    }

    #[test]
    fn test_skills_dir_global() {
        let dir = get_skills_dir(true);
        assert!(dir.ends_with("skills"));
    }

    #[test]
    fn test_skills_dir_project() {
        let dir = get_skills_dir(false);
        assert!(dir.ends_with("skills"));
    }

    #[test]
    fn test_input_history_dir() {
        let dir = get_input_history_dir();
        assert!(dir.ends_with("history"));
    }
}
