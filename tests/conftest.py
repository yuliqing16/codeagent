from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolate_user_home(monkeypatch, tmp_path):
    """Keep tests from reading or writing the developer's real home config."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: home)
