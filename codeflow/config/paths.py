"""Path management for configuration files"""

from pathlib import Path


def get_global_config_dir() -> Path:
    """Get global configuration directory (~/.codeflow)"""
    return Path.home() / ".codeflow"


def get_global_config_path() -> Path:
    """Get global config.yaml path"""
    return get_global_config_dir() / "config.yaml"


def get_project_config_dir() -> Path:
    """Get project-level configuration directory (./.codeflow)"""
    return Path.cwd() / ".codeflow"


def get_project_config_path() -> Path:
    """Get project config.yaml path"""
    return get_project_config_dir() / "config.yaml"


def get_skills_dir(global_scope: bool = True) -> Path:
    """Get skills directory"""
    base = get_global_config_dir() if global_scope else get_project_config_dir()
    return base / "skills"


def get_input_history_dir() -> Path:
    """Get input history directory (~/.codeflow/history/)"""
    return get_global_config_dir() / "history"
