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
        padding: 1;
        background: #111827;
    }
    
    .preview-header {
        text-style: bold;
        color: #e6edf7;
        margin-bottom: 1;
    }

    .preview-meta {
        color: #8b9bb0;
        margin-bottom: 1;
    }
    
    .preview-content {
        margin: 0;
    }
    
    .preview-error {
        color: #f87171;
    }

    .preview-empty {
        color: #8b9bb0;
        background: #0f1723;
        border: round #263244;
        padding: 1;
    }
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._current_file: str = ""
        self._current_content: str = ""
    
    @property
    def current_file(self) -> str:
        return self._current_file

    def compose(self):
        """Render the default empty state."""
        yield Static(Text("Preview", style="bold"), classes="preview-header")
        yield Static(
            Text("暂无预览\n读取文件或写入文件后会显示在这里。", style="#8b9bb0"),
            classes="preview-empty",
        )

    def _clear_children(self):
        for child in list(self.children):
            child.remove()

    def _show_empty_state(self):
        if not self.is_mounted:
            return

        self._clear_children()
        self.mount(Static(Text("Preview", style="bold"), classes="preview-header"))
        self.mount(
            Static(
                Text("暂无预览\n读取文件或写入文件后会显示在这里。", style="#8b9bb0"),
                classes="preview-empty",
            )
        )
    
    def clear(self):
        """Clear the preview"""
        self._current_file = ""
        self._current_content = ""
        if self.is_mounted:
            self._show_empty_state()
    
    def show_file(self, path: str, content: str, language: str = None):
        """Display file content with syntax highlighting"""
        self._current_file = path
        self._current_content = content
        
        # Clear existing content
        if not self.is_mounted:
            return

        self._clear_children()
        
        # Header
        header = Text(path, style="bold")
        self.mount(Static(header, classes="preview-header"))
        self.mount(
            Static(
                Text(f"{len(content.splitlines())} lines", style="#8b9bb0"),
                classes="preview-meta",
            )
        )
        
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
        
        if not self.is_mounted:
            return

        self._clear_children()
        
        header = Text(f"Diff: {filename}", style="bold yellow")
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
        if not self.is_mounted:
            return

        self._clear_children()
        
        error_text = Text(f"Error: {message}", style="red")
        self.mount(Static(error_text, classes="preview-error"))
    
    def show_loading(self, path: str):
        """Show loading indicator"""
        if not self.is_mounted:
            return

        self._clear_children()
        
        loading_text = Text(f"Loading {path}...", style="yellow")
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
