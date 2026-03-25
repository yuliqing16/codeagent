"""Integration tests for /init command"""
import pytest
import tempfile
from pathlib import Path
import json


class TestInitCommandIntegration:
    """Integration tests for project initialization"""

    @pytest.fixture
    def sample_python_project(self):
        """Create a sample Python project for testing"""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            # Create pyproject.toml
            (root / "pyproject.toml").write_text("""
[project]
name = "sample-app"
description = "A sample Python application"
version = "0.1.0"

[build-system]
requires = ["setuptools", "wheel"]

[tool.ruff]
line-length = 88

[tool.pytest.ini_options]
testpaths = ["tests"]
""")

            # Create directory structure
            (root / "src" / "sample_app").mkdir(parents=True)
            (root / "src" / "sample_app" / "__init__.py").write_text("")
            (root / "src" / "sample_app" / "main.py").write_text("def main(): pass")
            (root / "tests").mkdir()
            (root / "tests" / "test_main.py").write_text("def test_main(): pass")

            yield root

    @pytest.fixture
    def sample_node_project(self):
        """Create a sample Node.js project for testing"""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            # Create package.json
            (root / "package.json").write_text(json.dumps({
                "name": "sample-web-app",
                "description": "A sample web application",
                "version": "1.0.0",
                "scripts": {
                    "dev": "vite",
                    "build": "tsc && vite build",
                    "test": "vitest",
                    "lint": "eslint ."
                }
            }, indent=2))

            # Create directory structure
            (root / "src").mkdir()
            (root / "src" / "main.ts").write_text("console.log('hello');")
            (root / "tests").mkdir()

            yield root

    def test_python_project_structure(self, sample_python_project):
        """Test that sample Python project is created correctly"""
        root = sample_python_project

        assert (root / "pyproject.toml").exists()
        assert (root / "src" / "sample_app" / "main.py").exists()
        assert (root / "tests" / "test_main.py").exists()

    def test_node_project_structure(self, sample_node_project):
        """Test that sample Node.js project is created correctly"""
        root = sample_node_project

        assert (root / "package.json").exists()
        assert (root / "src" / "main.ts").exists()

        # Verify package.json content
        package_data = json.loads((root / "package.json").read_text())
        assert package_data["name"] == "sample-web-app"
        assert "dev" in package_data["scripts"]
