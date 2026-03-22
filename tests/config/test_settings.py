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
