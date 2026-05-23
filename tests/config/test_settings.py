import pytest
from pathlib import Path
from codeflow.config.paths import get_global_config_path, get_project_config_path


def test_get_global_config_path():
    path = get_global_config_path()
    assert path.name == "config.yaml"
    assert ".codeflow" in str(path)


def test_get_project_config_path():
    path = get_project_config_path()
    assert path.name == "config.yaml"
    assert ".codeflow" in str(path)


import tempfile
import os
from codeflow.config.settings import Settings, load_settings, DEFAULT_CONFIG
import tomllib


def test_default_settings():
    settings = Settings()
    assert settings.model.base_url == "https://api.openai.com/v1"
    assert settings.tools.security_level == "simple"
    assert settings.tools.allow_workspace_escape is False


def test_settings_from_env():
    os.environ["OPENAI_API_KEY"] = "test-key-123"
    settings = Settings()
    assert settings.model.api_key == "test-key-123"


def test_load_settings_from_file():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        f.write("model:\n  base_url: https://custom.api.com/v1\n")
        f.flush()
        settings = load_settings(f.name)
        assert settings.model.base_url == "https://custom.api.com/v1"


def test_load_tool_safety_settings_from_file():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        f.write(
            "tools:\n"
            "  security_level: strict\n"
            "  allow_workspace_escape: true\n"
        )
        f.flush()
        settings = load_settings(f.name)

    assert settings.tools.security_level == "strict"
    assert settings.tools.allow_workspace_escape is True


from codeflow.config.settings import save_settings, ModelSettings


def test_retry_settings_defaults():
    """Test RetrySettings has correct default values"""
    from codeflow.config.settings import RetrySettings
    
    settings = RetrySettings()
    assert settings.max_attempts == 5
    assert settings.initial_wait == 1.0
    assert settings.max_wait == 60.0
    assert settings.jitter == 5.0
    assert settings.retry_on_timeout is True
    assert settings.retry_on_429 is True
    assert settings.retry_on_5xx is True
    assert settings.retry_on_network is True


def test_settings_includes_retry():
    """Test Settings includes retry configuration"""
    from codeflow.config.settings import Settings
    
    settings = Settings()
    assert hasattr(settings, 'retry')
    assert settings.retry.max_attempts == 5


def test_save_settings():
    """Test saving settings to file"""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "config.yaml"
        
        settings = Settings(
            model=ModelSettings(
                base_url="https://api.example.com/v1",
                api_key="test-key",
                current_model="gpt-4"
            )
        )
        
        save_settings(settings, config_path)
        
        # Verify file was created
        assert config_path.exists()
        
        # Verify content
        content = config_path.read_text()
        assert "base_url: https://api.example.com/v1" in content
        assert "current_model: gpt-4" in content


def test_pyproject_includes_webfetch_dependencies():
    pyproject_path = Path(__file__).resolve().parents[2] / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    dependencies = data["project"]["dependencies"]

    assert any(dep.startswith("aiohttp") for dep in dependencies)
    assert any(dep.startswith("html2text") for dep in dependencies)
