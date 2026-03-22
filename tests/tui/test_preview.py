import pytest
from codeflow.tui.widgets.preview import PreviewWidget


def test_preview_detect_language():
    """Test language detection from file extension"""
    widget = PreviewWidget()
    
    assert widget._detect_language("test.py") == "python"
    assert widget._detect_language("app.js") == "javascript"
    assert widget._detect_language("config.yaml") == "yaml"
    assert widget._detect_language("README.md") == "markdown"
    assert widget._detect_language("unknown.xyz") == "text"


def test_preview_clear():
    """Test clearing preview"""
    widget = PreviewWidget()
    widget._current_file = "test.py"
    widget._current_content = "print('hello')"
    
    widget.clear()
    
    assert widget._current_file == ""
    assert widget._current_content == ""


def test_preview_current_file_property():
    """Test current_file property"""
    widget = PreviewWidget()
    
    assert widget.current_file == ""
    
    widget._current_file = "example.py"
    assert widget.current_file == "example.py"


def test_preview_detect_language_special_files():
    """Test language detection for special files"""
    widget = PreviewWidget()
    
    assert widget._detect_language("Dockerfile") == "dockerfile"
    assert widget._detect_language("package.json") == "json"
    assert widget._detect_language("settings.toml") == "toml"


def test_preview_detect_language_case_insensitive():
    """Test language detection is case insensitive for extensions"""
    widget = PreviewWidget()
    
    assert widget._detect_language("test.PY") == "python"
    assert widget._detect_language("app.JS") == "javascript"
    assert widget._detect_language("config.YAML") == "yaml"
