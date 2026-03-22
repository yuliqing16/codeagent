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


def test_default_settings():
    settings = Settings()
    assert settings.model.base_url == "https://api.openai.com/v1"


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


from codeflow.config.settings import save_settings, ModelSettings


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
