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
    assert settings.subagent.default_max_turns == 50
    assert settings.subagent.default_timeout == 1800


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


def test_load_settings_from_toml_file():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(
            "[model]\n"
            'current_endpoint = "work"\n'
            'current_model = "work/gpt-5"\n'
            "\n"
            "[[model.endpoints]]\n"
            'id = "work"\n'
            'name = "Work"\n'
            'base_url = "https://work.example.com/v1"\n'
            'api_key = "work-key"\n'
            'protocol = "responses"\n'
            'default_model = "gpt-5"\n'
            "enabled = true\n"
            "\n"
            "[[model.endpoints]]\n"
            'id = "local"\n'
            'name = "Local"\n'
            'base_url = "https://local.example.com/v1"\n'
            'api_key = "local-key"\n'
            'default_model = "llama3"\n'
            "enabled = true\n"
        )
        f.flush()
        settings = load_settings(f.name)

    assert settings.model.current_endpoint == "work"
    assert len(settings.model.endpoints) == 2
    assert settings.model.endpoint_by_id("work").base_url == "https://work.example.com/v1"
    assert settings.model.endpoint_by_id("local").default_model == "llama3"


def test_load_settings_from_toml_keyed_endpoint_tables():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(
            "[model]\n"
            'current_endpoint = "work"\n'
            'current_model = "work/gpt-5"\n'
            "\n"
            "[model.endpoints.work]\n"
            'name = "Work"\n'
            'base_url = "https://work.example.com/v1"\n'
            'api_key = "work-key"\n'
            'protocol = "responses"\n'
            'default_model = "gpt-5"\n'
            "enabled = true\n"
            "\n"
            "[model.endpoints.local]\n"
            'name = "Local"\n'
            'base_url = "https://local.example.com/v1"\n'
            'api_key = "local-key"\n'
            'default_model = "llama3"\n'
        )
        f.flush()
        settings = load_settings(f.name)

    assert settings.model.current_endpoint == "work"
    assert len(settings.model.endpoints) == 2
    assert settings.model.endpoint_by_id("work").protocol == "responses"
    assert settings.model.endpoint_by_id("local").default_model == "llama3"


def test_load_settings_reads_legacy_codflow_toml(monkeypatch, tmp_path):
    home = tmp_path / "home"
    legacy_config_dir = home / ".codflow"
    legacy_config_dir.mkdir(parents=True)
    (legacy_config_dir / "config.toml").write_text(
        "[model]\n"
        'current_endpoint = "work"\n'
        'current_model = "work/gpt-5"\n'
        "\n"
        "[[model.endpoints]]\n"
        'id = "work"\n'
        'name = "Work"\n'
        'base_url = "https://work.example.com/v1"\n'
        'api_key = "work-key"\n'
        'default_model = "gpt-5"\n'
        "\n"
        "[[model.endpoints]]\n"
        'id = "local"\n'
        'name = "Local"\n'
        'base_url = "https://local.example.com/v1"\n'
        'api_key = "local-key"\n'
        'default_model = "llama3"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(
        "codeflow.config.paths.get_project_config_path",
        lambda: tmp_path / "missing-project.yaml",
    )

    settings = load_settings()

    assert settings.model.current_endpoint == "work"
    assert len(settings.model.endpoints) == 2
    assert settings.model.endpoint_by_id("work") is not None
    assert settings.model.endpoint_by_id("local") is not None


def test_load_settings_legacy_fields_override_inherited_endpoint(monkeypatch, tmp_path):
    global_path = tmp_path / "global.yaml"
    project_path = tmp_path / "missing-project.yaml"
    explicit_path = tmp_path / "explicit.yaml"

    global_path.write_text(
        "model:\n"
        "  base_url: https://global.example.com/v1\n"
        "  api_key: global-key\n"
        "  current_model: global-model\n"
        "  current_endpoint: default\n"
        "  endpoints:\n"
        "    - id: default\n"
        "      name: Global\n"
        "      base_url: https://global.example.com/v1\n"
        "      api_key: global-key\n"
        "      protocol: chat\n"
        "      default_model: global-model\n"
        "      enabled: true\n"
        "      request_params:\n"
        "        temperature: 1\n"
    )
    explicit_path.write_text(
        "model:\n"
        "  base_url: https://explicit.example.com/v1\n"
        "  api_key: explicit-key\n"
        "  current_model: explicit-model\n"
        "  request_params:\n"
        "    temperature: 0\n"
    )
    monkeypatch.setattr(
        "codeflow.config.paths.get_global_config_path",
        lambda: global_path,
    )
    monkeypatch.setattr(
        "codeflow.config.paths.get_project_config_path",
        lambda: project_path,
    )

    settings = load_settings(str(explicit_path))
    endpoint = settings.model.endpoint_by_id("default")

    assert endpoint is not None
    assert settings.model.base_url == "https://explicit.example.com/v1"
    assert settings.model.api_key == "explicit-key"
    assert settings.model.current_model == "explicit-model"
    assert settings.model.request_params == {"temperature": 0}
    assert endpoint.base_url == "https://explicit.example.com/v1"
    assert endpoint.api_key == "explicit-key"
    assert endpoint.default_model == "explicit-model"
    assert endpoint.request_params == {"temperature": 0}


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


from codeflow.config.settings import save_settings, ModelEndpointSettings, ModelSettings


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


def test_save_settings_writes_toml_when_target_is_toml():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "config.toml"
        settings = Settings(
            model=ModelSettings(
                current_endpoint="work",
                current_model="work/gpt-5",
                endpoints=[
                    ModelEndpointSettings(
                        id="work",
                        name="Work",
                        base_url="https://work.example.com/v1",
                        api_key="work-key",
                        protocol="responses",
                        default_model="gpt-5",
                        request_params={"temperature": 0},
                    ),
                    ModelEndpointSettings(
                        id="local",
                        name="Local",
                        base_url="https://local.example.com/v1",
                        api_key="local-key",
                        default_model="llama3",
                    ),
                ],
            )
        )

        save_settings(settings, config_path)
        loaded = load_settings(str(config_path))

        assert loaded.model.current_endpoint == "work"
        assert len(loaded.model.endpoints) == 2
        assert loaded.model.endpoint_by_id("work").request_params == {"temperature": 0}


def test_save_settings_defaults_to_existing_legacy_codflow_toml(monkeypatch, tmp_path):
    home = tmp_path / "home"
    legacy_config_dir = home / ".codflow"
    legacy_config_dir.mkdir(parents=True)
    legacy_config_path = legacy_config_dir / "config.toml"
    legacy_config_path.write_text(
        "[model]\n"
        'current_endpoint = "work"\n'
        "\n"
        "[[model.endpoints]]\n"
        'id = "work"\n'
        'name = "Work"\n'
        'base_url = "https://old.example.com/v1"\n'
        'api_key = "old-key"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(Path, "home", lambda: home)

    settings = Settings(
        model=ModelSettings(
            current_endpoint="work",
            current_model="work/gpt-5",
            endpoints=[
                ModelEndpointSettings(
                    id="work",
                    name="Work",
                    base_url="https://new.example.com/v1",
                    api_key="new-key",
                    default_model="gpt-5",
                )
            ],
        )
    )

    save_settings(settings)
    loaded = load_settings()

    assert legacy_config_path.read_text(encoding="utf-8").startswith("[model]")
    assert loaded.model.endpoint_by_id("work").base_url == "https://new.example.com/v1"
    assert not (home / ".codeflow" / "config.yaml").exists()


def test_model_settings_migrates_legacy_endpoint_fields():
    settings = ModelSettings(
        base_url="https://legacy.example.com/v1",
        api_key="legacy-key",
        current_model="legacy-model",
    )

    assert len(settings.endpoints) == 1
    endpoint = settings.endpoints[0]
    assert endpoint.id == "default"
    assert endpoint.base_url == "https://legacy.example.com/v1"
    assert endpoint.api_key == "legacy-key"
    assert endpoint.default_model == "legacy-model"
    assert endpoint.protocol == "chat"
    assert settings.current_endpoint == "default"


def test_model_settings_backfills_placeholder_default_endpoint_from_legacy_fields():
    settings = ModelSettings(
        base_url="https://legacy.example.com/v1",
        api_key="legacy-key",
        current_model="legacy-model",
        request_params={"temperature": 0},
        current_endpoint="default",
        endpoints=[
            ModelEndpointSettings(
                id="default",
                name="OpenAI",
                base_url="https://api.openai.com/v1",
                api_key="",
                default_model="",
                request_params={},
            )
        ],
    )

    endpoint = settings.endpoint_by_id("default")
    assert endpoint is not None
    assert endpoint.base_url == "https://legacy.example.com/v1"
    assert endpoint.api_key == "legacy-key"
    assert endpoint.default_model == "legacy-model"
    assert endpoint.request_params == {"temperature": 0}
    assert settings.base_url == "https://legacy.example.com/v1"
    assert settings.api_key == "legacy-key"
    assert settings.current_model == "legacy-model"


def test_model_settings_backfills_blank_default_endpoint_from_legacy_fields():
    settings = ModelSettings(
        base_url="https://legacy.example.com/v1",
        api_key="legacy-key",
        current_model="legacy-model",
        request_params={"temperature": 0},
        current_endpoint="default",
        endpoints=[
            ModelEndpointSettings(
                id="default",
                name="Default",
                base_url="",
                api_key="",
                default_model="",
                request_params={},
            )
        ],
    )

    endpoint = settings.endpoint_by_id("default")
    assert endpoint is not None
    assert endpoint.base_url == "https://legacy.example.com/v1"
    assert endpoint.api_key == "legacy-key"
    assert endpoint.default_model == "legacy-model"
    assert endpoint.request_params == {"temperature": 0}
    assert settings.base_url == "https://legacy.example.com/v1"
    assert settings.api_key == "legacy-key"


def test_model_settings_keeps_explicit_endpoint_list():
    settings = ModelSettings(
        current_endpoint="work",
        current_model="gpt-4o",
        endpoints=[
            ModelEndpointSettings(
                id="work",
                name="Work",
                base_url="https://work.example.com/v1",
                api_key="work-key",
                protocol="responses",
                default_model="gpt-4o",
                enabled=True,
            )
        ],
    )

    assert len(settings.enabled_endpoints()) == 1
    assert settings.active_endpoint().id == "work"
    assert settings.active_endpoint().protocol == "responses"


def test_model_settings_uses_prefixed_model_endpoint_on_load():
    settings = ModelSettings(
        current_endpoint="openai",
        current_model="local/llama3",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                name="OpenAI",
                base_url="https://api.openai.example/v1",
                api_key="openai-key",
                default_model="gpt-4o",
            ),
            ModelEndpointSettings(
                id="local",
                name="Local",
                base_url="https://local.example/v1",
                api_key="local-key",
            ),
        ],
    )

    assert settings.current_endpoint == "local"
    assert settings.base_url == "https://local.example/v1"
    assert settings.api_key == "local-key"
    assert settings.active_endpoint().default_model == "llama3"


def test_model_settings_moves_current_endpoint_when_disabled():
    settings = ModelSettings(
        current_endpoint="openai",
        current_model="openai/gpt-4o",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                name="OpenAI",
                base_url="https://api.openai.example/v1",
                api_key="openai-key",
                default_model="gpt-4o",
                enabled=False,
            ),
            ModelEndpointSettings(
                id="local",
                name="Local",
                base_url="https://local.example/v1",
                api_key="local-key",
                default_model="llama3",
                enabled=True,
            ),
        ],
    )

    assert settings.current_endpoint == "local"
    assert settings.current_model == "local/llama3"
    assert settings.base_url == "https://local.example/v1"


def test_pyproject_includes_webfetch_dependencies():
    pyproject_path = Path(__file__).resolve().parents[2] / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    dependencies = data["project"]["dependencies"]

    assert any(dep.startswith("aiohttp") for dep in dependencies)
    assert any(dep.startswith("html2text") for dep in dependencies)
