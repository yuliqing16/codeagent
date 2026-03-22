"""Preview panel widget for displaying files"""

from pathlib import Path
from textual.widgets import Static, Tree
from textual.containers import VerticalScroll
from rich.syntax import Syntax
from rich.text import Text


class PreviewWidget(VerticalScroll):
    """Widget for previewing file contents"""
    
    DEFAULT_CSS = """
    PreviewWidget {
        height: 100%;
        overflow-y: auto;
    }
    
    .preview-header {
        text-style: bold;
        color: green;
        margin-bottom: 1;
    }
    
    .preview-content {
        margin: 1;
    }
    
    .preview-error {
        color: red;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._current_file: str = ""
        self._current_content: str = ""
    
    @property
    def current_file(self) -> str:
        return self._current_file
    
    def clear(self):
        """Clear the preview"""
        self._current_file = ""
        self._current_content = ""
        for child in list(self.children):
            child.remove()
    
    def show_file(self, path: str, content: str, language: str = None):
        """Display file content with syntax highlighting"""
        self._current_file = path
        self._current_content = content
        
        # Clear existing content
        for child in list(self.children):
            child.remove()
        
        # Header
        header = Text(f"📄 {path}", style="bold green")
        self.mount(Static(header, classes="preview-header"))
        
        # Detect language from file extension if not provided
        if not language:
            language = self._detect_language(path)
        
        # Syntax highlighted content
        try:
            syntax = Syntax(
                content,
                language,
                theme="monokai",
                line_numbers=True,
                word_wrap=False,
            )
            self.mount(Static(syntax, classes="preview-content"))
        except Exception:
            # Fallback to plain text
            self.mount(Static(content, classes="preview-content"))
    
    def show_diff(self, old_content: str, new_content: str, filename: str = ""):
        """Display a diff view"""
        self._current_file = filename
        
        for child in list(self.children):
            child.remove()
        
        header = Text(f"📝 Diff: {filename}", style="bold yellow")
        self.mount(Static(header, classes="preview-header"))
        
        # Simple diff view
        old_lines = old_content.splitlines()
        new_lines = new_content.splitlines()
        
        diff_text = Text()
        
        # Show additions and deletions
        import difflib
        diff = difflib.unified_diff(old_lines, new_lines, lineterm="")
        
        for line in diff:
            if line.startswith("+") and not line.startswith("+++"):
                diff_text.append(line + "\n", style="green")
            elif line.startswith("-") and not line.startswith("---"):
                diff_text.append(line + "\n", style="red")
            elif line.startswith("@@"):
                diff_text.append(line + "\n", style="cyan")
            else:
                diff_text.append(line + "\n")
        
        self.mount(Static(diff_text, classes="preview-content"))
    
    def show_error(self, message: str):
        """Display an error message"""
        for child in list(self.children):
            child.remove()
        
        error_text = Text(f"❌ {message}", style="red")
        self.mount(Static(error_text, classes="preview-error"))
    
    def show_loading(self, path: str):
        """Show loading indicator"""
        for child in list(self.children):
            child.remove()
        
        loading_text = Text(f"⏳ Loading {path}...", style="yellow")
        self.mount(Static(loading_text))
    
    def _detect_language(self, path: str) -> str:
        """Detect language from file extension"""
        ext_map = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".jsx": "jsx",
            ".tsx": "tsx",
            ".java": "java",
            ".c": "c",
            ".cpp": "cpp",
            ".h": "c",
            ".hpp": "cpp",
            ".rs": "rust",
            ".go": "go",
            ".rb": "ruby",
            ".php": "php",
            ".swift": "swift",
            ".kt": "kotlin",
            ".scala": "scala",
            ".json": "json",
            ".yaml": "yaml",
            ".yml": "yaml",
            ".toml": "toml",
            ".xml": "xml",
            ".html": "html",
            ".css": "css",
            ".scss": "scss",
            ".md": "markdown",
            ".sh": "bash",
            ".bash": "bash",
            ".zsh": "zsh",
            ".sql": "sql",
            ".dockerfile": "dockerfile",
            "Dockerfile": "dockerfile",
        }
        
        ext = Path(path).suffix.lower()
        name = Path(path).name
        
        if name in ext_map:
            return ext_map[name]
        return ext_map.get(ext, "text")
