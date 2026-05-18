# Project Initialization Skill 实现计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 实现 `/init` 命令和 `project-initialization` skill，自动生成项目的 AGENTS.md 和渐进式文档结构

**Architecture:** 采用混合方案 - Python 工具收集项目信息，SubAgent 智能分析和生成文档。包含 skill 配置、斜杠命令、模板文件三层结构。

**Tech Stack:** Python, YAML, Markdown, Jinja2 (可选)

---

## 前置检查

在开始前，确认以下文件结构和现有实现：

```bash
# 检查现有命令注册位置
codeflow/commands/builtin.py
codeflow/commands/registry.py
codeflow/tui/app.py  (命令注册点)

# 检查 skill 加载机制
codeflow/skills/loader.py
codeflow/skills/builtin/  (现有 skill 示例)

# 检查 SubAgent 实现
codeflow/agent/subagent.py
```

---

## Task 1: 创建 Skill 配置文件

**Files:**
- Create: `codeflow/skills/builtin/project-initialization/skill.yaml`
- Create: `codeflow/skills/builtin/project-initialization/prompt.md`

**Step 1: 创建 skill.yaml**

```yaml
name: project-initialization
description: Analyze project structure and generate AGENTS.md with progressive documentation. MUST activate when user runs /init command.
version: 1.0.0
trigger:
  type: manual
keywords:
  - "init"
  - "initialize"
  - "generate agents.md"
prompt_file: prompt.md
as_subagent: true
max_turns: 15
timeout: 300
```

**Step 2: 创建 prompt.md**

```markdown
# Project Initialization Agent

You are a Project Documentation Specialist. Your task is to analyze the current project and generate comprehensive AGENTS.md documentation with progressive disclosure.

## Your Workflow

### Phase 1: Information Gathering

Use the available tools to collect project information:

1. **Scan Project Structure**
   - Use `list_directory` to scan top-level directories (max depth 2)
   - Identify project type by looking for config files

2. **Read Configuration Files**
   - Python: pyproject.toml, setup.py, requirements.txt, Pipfile
   - Node.js: package.json, package-lock.json, yarn.lock, pnpm-lock.yaml
   - Go: go.mod, go.sum
   - Rust: Cargo.toml, Cargo.lock
   - Java: pom.xml, build.gradle

3. **Detect Code Style Tools**
   - Look for: .eslintrc, .prettierrc, pyproject.toml [tool.ruff], .flake8, etc.
   - Check for pre-commit hooks: .pre-commit-config.yaml

4. **Identify Entry Points**
   - Python: __main__.py, main.py, app.py
   - Node.js: index.js, server.js, app.js
   - Go: main.go in cmd/ or root
   - Rust: src/main.rs

5. **Read README.md**
   - Extract project description and key information

### Phase 2: Analysis

Based on gathered information, determine:

- **Project Type**: python | nodejs | go | rust | java | unknown
- **Package Manager**: pip | poetry | pnpm | npm | yarn | cargo | maven | gradle
- **Build Tool**: setuptools | poetry | vite | webpack | cargo | maven
- **Test Framework**: pytest | vitest | jest | go test | cargo test
- **Code Quality**: ruff | black | eslint | prettier | clippy

### Phase 3: Document Generation

Generate the following files using `write_file` tool:

**1. AGENTS.md** (Always generate at project root)

Structure:
```markdown
# AGENTS.md

## Project Overview
[One-sentence description of what this project does]

## Quick Start
- Install: [command]
- Dev: [command]
- Build: [command]
- Test: [command]

## Architecture
[High-level architecture description in 2-3 sentences]

## Documentation
- [Commands](docs/COMMANDS.md) - Development commands and workflows
- [Architecture](docs/ARCHITECTURE.md) - Detailed architecture and data flow
- [Style Guide](docs/STYLE.md) - Code conventions and standards
```

**2. docs/COMMANDS.md** (Generate if non-standard commands detected)

**3. docs/ARCHITECTURE.md** (Generate if project has multiple modules)

**4. docs/STYLE.md** (Generate if lint/format config found)

### Phase 4: Smart Merge (If AGENTS.md exists)

1. Read existing AGENTS.md
2. Identify user-defined sections (not in standard template)
3. Preserve user content, update auto-generated sections
4. Mark with update timestamp

## Output Requirements

- AGENTS.md must be under 100 lines
- Use relative links for docs/
- Include only concrete, actionable information
- Don't repeat obvious information (e.g., "write tests")
- If uncertain, mark with "TODO: verify"

## Tools Available

- list_directory
- read_file
- search_file_content
- glob
- write_file
```

**Step 3: 创建目录结构**

```bash
mkdir -p codeflow/skills/builtin/project-initialization
```

**Step 4: 验证 skill 加载**

```bash
python3 -c "from codeflow.skills.loader import SkillLoader; loader = SkillLoader(); loader.load_all(); print('Skills:', loader.list_names())"
```

Expected: 列表中包含 `project-initialization`

**Step 5: Commit**

```bash
git add codeflow/skills/builtin/project-initialization/
git commit -m "feat: add project-initialization skill config and prompt"
```

---

## Task 2: 创建 /init 斜杠命令

**Files:**
- Modify: `codeflow/commands/builtin.py` (添加 InitCommand)
- Modify: `codeflow/tui/app.py` (注册命令)

**Step 1: 在 builtin.py 中添加 InitCommand 类**

```python
class InitCommand(BaseCommand):
    """Initialize project with AGENTS.md documentation"""
    
    name = "init"
    description = "Generate AGENTS.md and project documentation"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        """Execute the init command by activating project-initialization skill"""
        try:
            # Activate the project-initialization skill
            from codeflow.tools.skills import ActivateSkillTool
            tool = ActivateSkillTool(ctx.app.agent)
            
            # Pass working directory as input
            working_dir = ctx.app.settings.get_project_root() or "."
            result = await tool.execute(
                "project-initialization",
                f"Initialize project documentation for: {working_dir}"
            )
            
            return CommandResult(
                success=True,
                message=f"✅ Project initialization started\n\n{result}"
            )
        except Exception as e:
            return CommandResult(
                success=False,
                message=f"❌ Failed to initialize project: {e}"
            )
```

**Step 2: 在 app.py 中注册命令**

找到命令注册代码（通常在 setup 或 init 方法中）：

```python
# In codeflow/tui/app.py, find where commands are registered
# Add:
from codeflow.commands.builtin import InitCommand
self.command_registry.register(InitCommand())
```

**Step 3: 创建命令测试**

**Files:**
- Create: `tests/commands/test_init.py`

```python
"""Tests for the /init command"""
import pytest
from unittest.mock import MagicMock, AsyncMock
from codeflow.commands.builtin import InitCommand
from codeflow.commands.base import CommandContext


class TestInitCommand:
    """Test suite for InitCommand"""
    
    @pytest.fixture
    def command(self):
        return InitCommand()
    
    @pytest.fixture
    def mock_context(self):
        ctx = MagicMock(spec=CommandContext)
        ctx.app = MagicMock()
        ctx.app.agent = MagicMock()
        ctx.args = []
        ctx.raw_input = ""
        return ctx
    
    @pytest.mark.asyncio
    async def test_init_command_triggers_skill(self, command, mock_context):
        """Test that /init activates project-initialization skill"""
        # Arrange
        mock_tool = AsyncMock()
        mock_tool.execute.return_value = "Documentation generated successfully"
        
        with patch('codeflow.commands.builtin.ActivateSkillTool', return_value=mock_tool):
            # Act
            result = await command.execute(mock_context)
            
            # Assert
            assert result.success is True
            assert "initialization started" in result.message
            mock_tool.execute.assert_called_once_with(
                "project-initialization",
                ANY  # working directory path
            )
    
    @pytest.mark.asyncio
    async def test_init_command_handles_error(self, command, mock_context):
        """Test error handling when skill activation fails"""
        # Arrange
        mock_tool = AsyncMock()
        mock_tool.execute.side_effect = Exception("Skill not found")
        
        with patch('codeflow.commands.builtin.ActivateSkillTool', return_value=mock_tool):
            # Act
            result = await command.execute(mock_context)
            
            # Assert
            assert result.success is False
            assert "Failed to initialize" in result.message
```

**Step 4: 运行测试**

```bash
pytest tests/commands/test_init.py -v
```

Expected: All tests PASS

**Step 5: Commit**

```bash
git add codeflow/commands/builtin.py tests/commands/test_init.py
git commit -m "feat: add /init command to trigger project initialization"
```

---

## Task 3: 创建模板文件

**Files:**
- Create: `codeflow/skills/builtin/project-initialization/templates/agents.md.j2`
- Create: `codeflow/skills/builtin/project-initialization/templates/docs/commands.md`
- Create: `codeflow/skills/builtin/project-initialization/templates/docs/architecture.md`
- Create: `codeflow/skills/builtin/project-initialization/templates/docs/style.md`

**Step 1: 创建 AGENTS.md 模板**

```markdown
{# templates/agents.md.j2 #}
# AGENTS.md

<!-- auto-generated by codeflow /init - {{ timestamp }} -->

## Project Overview
{{ project.description or "A software project." }}

## Quick Start
{% if commands.install %}- **Install**: `{{ commands.install }}`{% endif %}
{% if commands.dev %}- **Dev**: `{{ commands.dev }}`{% endif %}
{% if commands.build %}- **Build**: `{{ commands.build }}`{% endif %}
{% if commands.test %}- **Test**: `{{ commands.test }}`{% endif %}
{% if commands.lint %}- **Lint**: `{{ commands.lint }}`{% endif %}

## Architecture
{{ architecture.summary or "Standard project structure." }}

{% if docs.has_commands_doc or docs.has_architecture_doc or docs.has_style_doc %}
## Documentation
{% if docs.has_commands_doc %}- [Commands](docs/COMMANDS.md) - Development commands and workflows{% endif %}
{% if docs.has_architecture_doc %}- [Architecture](docs/ARCHITECTURE.md) - Detailed architecture and data flow{% endif %}
{% if docs.has_style_doc %}- [Style Guide](docs/STYLE.md) - Code conventions and standards{% endif %}
{% endif %}

---
*Last updated: {{ timestamp }}*
```

**Step 2: 创建 docs/COMMANDS.md 模板**

```markdown
# Commands & Workflows

## Development Commands

### Installation
```bash
{{ commands.install or "# TODO: add install command" }}
```

### Development Server
```bash
{{ commands.dev or "# TODO: add dev command" }}
```

### Building
```bash
{{ commands.build or "# TODO: add build command" }}
```

### Testing
```bash
{{ commands.test or "# TODO: add test command" }}
```

{% if commands.lint %}
### Code Quality
```bash
{{ commands.lint }}
```
{% endif %}

## Common Tasks

{% if project.type == 'python' %}
### Adding Dependencies
```bash
# Add runtime dependency
{{ package_manager }} add <package>

# Add development dependency
{{ package_manager }} add --dev <package>
```
{% elif project.type == 'nodejs' %}
### Adding Dependencies
```bash
# Add runtime dependency
{{ package_manager }} add <package>

# Add development dependency
{{ package_manager }} add -D <package>
```
{% endif %}

### Running Single Test
```bash
{{ commands.test_single or "# TODO: add single test command" }}
```
```

**Step 3: 创建 docs/ARCHITECTURE.md 模板**

```markdown
# Architecture

## Overview
{{ architecture.overview or project.description }}

## Directory Structure

```
{{ directory_tree }}
```

## Core Modules

{% for module in architecture.core_modules %}
### {{ module.name }}
{{ module.description }}
- **Path**: `{{ module.path }}`
- **Key Files**: {{ module.files | join(', ') }}

{% endfor %}

{% if architecture.entry_points %}
## Entry Points

{% for entry in architecture.entry_points %}
- `{{ entry.path }}` - {{ entry.description }}
{% endfor %}
{% endif %}

{% if architecture.data_flow %}
## Data Flow
{{ architecture.data_flow }}
{% endif %}

## Dependencies

{% if project.dependencies %}
### Production
{% for dep in project.dependencies %}
- {{ dep }}
{% endfor %}
{% endif %}

{% if project.dev_dependencies %}
### Development
{% for dep in project.dev_dependencies %}
- {{ dep }}
{% endfor %}
{% endif %}
```

**Step 4: 创建 docs/STYLE.md 模板**

```markdown
# Style Guide

## Code Conventions

{% if style.formatter %}
### Formatting
- **Tool**: {{ style.formatter }}
- **Command**: `{{ commands.format }}`
{% endif %}

{% if style.linter %}
### Linting
- **Tool**: {{ style.linter }}
- **Command**: `{{ commands.lint }}`
{% endif %}

{% if style.conventions %}
### Naming Conventions
{% for convention in style.conventions %}
- {{ convention }}
{% endfor %}
{% endif %}

## Pre-commit Hooks

{% if style.pre_commit %}
This project uses pre-commit hooks. Install with:
```bash
pre-commit install
```

Hooks configured:
{% for hook in style.pre_commit_hooks %}
- {{ hook }}
{% endfor %}
{% else %}
No pre-commit hooks configured.
{% endif %}

## Type Checking

{% if style.type_checker %}
- **Tool**: {{ style.type_checker }}
- **Command**: `{{ commands.type_check }}`
{% endif %}
```

**Step 5: 创建 templates 目录**

```bash
mkdir -p codeflow/skills/builtin/project-initialization/templates/docs
```

**Step 6: Commit**

```bash
git add codeflow/skills/builtin/project-initialization/templates/
git commit -m "feat: add AGENTS.md and progressive doc templates"
```

---

## Task 4: 创建文档生成模块

**Files:**
- Create: `codeflow/skills/builtin/project-initialization/analyzer.py`
- Create: `tests/skills/test_project_initialization.py`

**Step 1: 创建 analyzer.py**

```python
"""Project analysis utilities for initialization skill"""
from pathlib import Path
from typing import Any
import json
import yaml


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
            content = pyproject.read_text()
            # Extract basic info from pyproject.toml
            if 'name = "' in content:
                config["name"] = content.split('name = "')[1].split('"')[0]
            if 'description = "' in content:
                config["description"] = content.split('description = "')[1].split('"')[0]
        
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
```

**Step 2: 创建测试文件**

```python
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
```

**Step 3: 运行测试**

```bash
pytest tests/skills/test_project_initialization.py -v
```

Expected: All tests PASS

**Step 4: Commit**

```bash
git add codeflow/skills/builtin/project-initialization/analyzer.py
git add tests/skills/test_project_initialization.py
git commit -m "feat: add project analyzer module with tests"
```

---

## Task 5: 集成测试和验证

**Files:**
- Create: `tests/integration/test_init_command.py`

**Step 1: 创建集成测试**

```python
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
    
    @pytest.mark.asyncio
    async def test_init_generates_agents_md(self, sample_python_project):
        """Test that /init generates AGENTS.md"""
        # This would be a full integration test
        # that actually runs the skill through the command
        pass  # TODO: implement when skill execution is ready
```

**Step 2: 验证整体流程**

```bash
# Test skill loading
python3 -c "
from codeflow.skills.loader import SkillLoader
loader = SkillLoader()
loader.load_all()
skill = loader.get('project-initialization')
print(f'Skill loaded: {skill.name}')
print(f'Description: {skill.description}')
print(f'As subagent: {skill.config.as_subagent}')
"

# Test command registration
python3 -c "
from codeflow.commands.builtin import InitCommand
cmd = InitCommand()
print(f'Command: /{cmd.name}')
print(f'Description: {cmd.description}')
"
```

Expected: Both commands output valid information

**Step 3: 运行完整测试套件**

```bash
pytest tests/commands/test_init.py tests/skills/test_project_initialization.py -v
```

Expected: All tests PASS

**Step 4: 最终 Commit**

```bash
git add tests/integration/test_init_command.py
git commit -m "test: add integration tests for /init command"
```

---

## Task 6: 更新文档

**Files:**
- Modify: `AGENTS.md` (如果适用)
- Modify: `codeflow/skills/builtin/using-superpowers/prompt.md` (添加新 skill)

**Step 1: 更新 using-superpowers skill**

在 prompt.md 的 Available Skills 表格中添加：

```markdown
| **project-initialization** | When running /init | Generate AGENTS.md and project documentation |
```

**Step 2: Commit**

```bash
git add codeflow/skills/builtin/using-superpowers/prompt.md
git commit -m "docs: add project-initialization to superpowers guide"
```

---

## 验证清单

在完成所有任务后，验证以下内容：

- [ ] `project-initialization` skill 文件完整（skill.yaml + prompt.md）
- [ ] `/init` 命令注册并能触发 skill
- [ ] 模板文件存在（agents.md.j2 + docs/）
- [ ] analyzer.py 模块能正确分析项目
- [ ] 单元测试全部通过
- [ ] 集成测试框架就位
- [ ] 文档已更新

## 后续优化（可选）

1. **支持更多项目类型**：Java、Ruby、C++ 等
2. **智能合并算法**：更精确地识别和保留用户内容
3. **可视化依赖图**：生成 Mermaid 图表
4. **增量更新**：只更新发生变化的部分
5. **模板自定义**：允许用户自定义模板
