"""Tests for project initialization skill"""
import pytest
import json
from pathlib import Path
from codeflow.skills.builtin.project_initialization.analyzer import ProjectAnalyzer


class TestProjectAnalyzer:
    """Test suite for ProjectAnalyzer"""
    
    @pytest.fixture
    def temp_project(self, tmp_path):
        """Create a temporary Python project"""
        # Create pyproject.toml
        pyproject = tmp_path / "pyproject.toml"
        pyproject.write_text("""
[project]
name = "test-project"
description = "A test project"

[tool.ruff]
line-length = 88
""")
        return tmp_path
    
    def test_detect_python_project(self, temp_project):
        """Test Python project detection"""
        analyzer = ProjectAnalyzer(str(temp_project))
        result = analyzer.analyze()
        
        assert result["project"]["type"] == "python"
        assert result["project"]["name"] == "test-project"
    
    def test_detect_node_project(self, tmp_path):
        """Test Node.js project detection"""
        # Create package.json
        package_json = tmp_path / "package.json"
        package_json.write_text(json.dumps({
            "name": "test-app",
            "description": "Test application",
            "scripts": {
                "dev": "vite",
                "build": "tsc && vite build",
                "test": "vitest"
            }
        }))
        
        analyzer = ProjectAnalyzer(str(tmp_path))
        result = analyzer.analyze()
        
        assert result["project"]["type"] == "nodejs"
        assert result["commands"]["dev"] == "npm run dev"
        assert result["commands"]["build"] == "npm run build"
    
    def test_detect_code_style(self, temp_project):
        """Test code style detection"""
        analyzer = ProjectAnalyzer(str(temp_project))
        result = analyzer.analyze()
        
        assert result["style"]["linter"] == "ruff"

    def test_detect_go_project(self, tmp_path):
        """Test Go project detection"""
        # Create go.mod
        go_mod = tmp_path / "go.mod"
        go_mod.write_text('''module github.com/example/testapp

go 1.21
''')
        
        analyzer = ProjectAnalyzer(str(tmp_path))
        result = analyzer.analyze()
        
        assert result["project"]["type"] == "go"
        assert result["project"]["package_manager"] == "go"

    def test_detect_rust_project(self, tmp_path):
        """Test Rust project detection"""
        # Create Cargo.toml
        cargo_toml = tmp_path / "Cargo.toml"
        cargo_toml.write_text('''[package]
name = "test-app"
version = "0.1.0"
edition = "2021"
''')
        
        analyzer = ProjectAnalyzer(str(tmp_path))
        result = analyzer.analyze()
        
        assert result["project"]["type"] == "rust"
        assert result["project"]["package_manager"] == "cargo"

    def test_detect_unknown_project(self, tmp_path):
        """Test unknown project type detection"""
        # Create a random file but no recognizable config
        (tmp_path / "random.txt").write_text("not a project")
        
        analyzer = ProjectAnalyzer(str(tmp_path))
        result = analyzer.analyze()
        
        assert result["project"]["type"] == "unknown"
        assert result["project"]["description"] == "Unknown project type"
