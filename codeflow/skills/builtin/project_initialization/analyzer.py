"""Project analysis utilities for initialization skill"""
from pathlib import Path
from typing import Any
import json


class ProjectAnalyzer:
    """Analyze project structure and extract information"""
    
    def __init__(self, root_path: str = "."):
        self.root = Path(root_path).resolve()
        self.config: dict[str, Any] = {}
    
    def analyze(self) -> dict[str, Any]:
        """Run full project analysis"""
        return {
            "project": self._detect_project_type(),
            "commands": self._extract_commands(),
            "architecture": self._analyze_architecture(),
            "style": self._detect_code_style(),
        }
    
    def _detect_project_type(self) -> dict[str, Any]:
        """Detect project type and basic info"""
        # Check for Python
        if (self.root / "pyproject.toml").exists():
            return self._parse_python_project()
        
        # Check for Node.js
        if (self.root / "package.json").exists():
            return self._parse_node_project()
        
        # Check for Go
        if (self.root / "go.mod").exists():
            return self._parse_go_project()
        
        # Check for Rust
        if (self.root / "Cargo.toml").exists():
            return self._parse_rust_project()
        
        return {"type": "unknown", "description": "Unknown project type"}
    
    def _parse_python_project(self) -> dict[str, Any]:
        """Parse Python project configuration"""
        pyproject = self.root / "pyproject.toml"
        config = {"type": "python", "package_manager": "pip"}

        if pyproject.exists():
            try:
                import tomllib
                with open(pyproject, "rb") as f:
                    pyproject_data = tomllib.load(f)

                # Extract project info from [project] section
                project_data = pyproject_data.get("project", {})
                config["name"] = project_data.get("name", "")
                config["description"] = project_data.get("description", "")

            except Exception:
                # Fallback: try to read as text if TOML parsing fails
                pass

        # Check for Poetry
        if (self.root / "poetry.lock").exists():
            config["package_manager"] = "poetry"

        return config
    
    def _parse_node_project(self) -> dict[str, Any]:
        """Parse Node.js project configuration"""
        package_json = self.root / "package.json"
        config = {"type": "nodejs", "package_manager": "npm"}
        
        if package_json.exists():
            data = json.loads(package_json.read_text())
            config["name"] = data.get("name", "")
            config["description"] = data.get("description", "")
        
        # Detect package manager
        if (self.root / "pnpm-lock.yaml").exists():
            config["package_manager"] = "pnpm"
        elif (self.root / "yarn.lock").exists():
            config["package_manager"] = "yarn"
        
        return config
    
    def _parse_go_project(self) -> dict[str, Any]:
        """Parse Go project configuration"""
        return {"type": "go", "package_manager": "go"}
    
    def _parse_rust_project(self) -> dict[str, Any]:
        """Parse Rust project configuration"""
        return {"type": "rust", "package_manager": "cargo"}
    
    def _extract_commands(self) -> dict[str, str]:
        """Extract common commands from config files"""
        commands = {}
        
        # Try package.json scripts
        package_json = self.root / "package.json"
        if package_json.exists():
            data = json.loads(package_json.read_text())
            scripts = data.get("scripts", {})
            commands["dev"] = self._find_script(scripts, ["dev", "start", "serve"])
            commands["build"] = self._find_script(scripts, ["build", "compile"])
            commands["test"] = self._find_script(scripts, ["test", "test:unit"])
            commands["lint"] = self._find_script(scripts, ["lint", "eslint"])
        
        # Try pyproject.toml
        pyproject = self.root / "pyproject.toml"
        if pyproject.exists():
            commands["test"] = "pytest"
            commands["lint"] = "ruff check ."
        
        return commands
    
    def _find_script(self, scripts: dict, names: list) -> str | None:
        """Find first matching script name"""
        for name in names:
            if name in scripts:
                return f"npm run {name}"
        return None
    
    def _analyze_architecture(self) -> dict[str, Any]:
        """Analyze project architecture"""
        return {
            "summary": "Standard project structure",
            "entry_points": [],
            "core_modules": []
        }
    
    def _detect_code_style(self) -> dict[str, Any]:
        """Detect code style configuration"""
        style = {}
        
        # Python
        if (self.root / "pyproject.toml").exists():
            content = (self.root / "pyproject.toml").read_text()
            if "[tool.ruff]" in content:
                style["linter"] = "ruff"
            if "[tool.black]" in content:
                style["formatter"] = "black"
        
        # Node.js
        if (self.root / ".eslintrc").exists() or (self.root / ".eslintrc.json").exists():
            style["linter"] = "eslint"
        if (self.root / ".prettierrc").exists():
            style["formatter"] = "prettier"
        
        return style
