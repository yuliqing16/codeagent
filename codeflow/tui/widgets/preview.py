"""Preview panel widget for displaying files"""

from pathlib import Path
from textual.widgets import Static, Tree
from textual.containers import VerticalScroll
from rich.syntax import Syntax
from rich.text import Text


class PreviewWidget(VerticalScroll):
    """Widget for previewing file contents"""

    can_focus = False
    MAX_PREVIEW_LINES = 2000
    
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
        self._header_widget = Static(classes="preview-header")
        self._meta_widget = Static(classes="preview-meta")
        self._body_widget = Static(classes="preview-empty")
    
    @property
    def current_file(self) -> str:
        return self._current_file

    def compose(self):
        """Render the default empty state."""
        yield self._header_widget
        yield self._meta_widget
        yield self._body_widget

    def on_mount(self):
        self._show_empty_state()

    def _set_body_mode(self, body_class: str):
        for class_name in ("preview-empty", "preview-content", "preview-error"):
            self._body_widget.remove_class(class_name)
        self._body_widget.add_class(body_class)

    def _show_empty_state(self):
        if not self.is_mounted:
            return

        self._header_widget.update(Text("Preview", style="bold"))
        self._meta_widget.update(Text(""))
        self._set_body_mode("preview-empty")
        self._body_widget.update(
            Text("暂无预览\n读取文件或写入文件后会显示在这里。", style="#8b9bb0")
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

        display_content, truncated = self._display_content(content)
        line_count = len(content.splitlines())
        meta = f"{line_count} lines"
        if truncated:
            meta += f" · showing first {self.MAX_PREVIEW_LINES}"
        self._header_widget.update(Text(path, style="bold"))
        self._meta_widget.update(Text(meta, style="#8b9bb0"))
        
        # Detect language from file extension if not provided
        if not language:
            language = self._detect_language(path)
        
        # Syntax highlighted content
        try:
            syntax = Syntax(
                display_content,
                language,
                theme="monokai",
                line_numbers=True,
                word_wrap=False,
            )
            self._set_body_mode("preview-content")
            self._body_widget.update(syntax)
        except Exception:
            # Fallback to plain text
            self._set_body_mode("preview-content")
            self._body_widget.update(display_content)

    def _display_content(self, content: str) -> tuple[str, bool]:
        """Return bounded preview content and whether it was truncated."""
        lines = content.splitlines()
        if len(lines) <= self.MAX_PREVIEW_LINES:
            return content, False
        displayed = lines[: self.MAX_PREVIEW_LINES]
        displayed.append(
            f"... preview truncated after {self.MAX_PREVIEW_LINES} lines "
            f"({len(lines) - self.MAX_PREVIEW_LINES} more lines hidden)"
        )
        return "\n".join(displayed), True
    
    def show_diff(self, old_content: str, new_content: str, filename: str = ""):
        """Display a diff view"""
        self._current_file = filename
        
        if not self.is_mounted:
            return

        self._header_widget.update(Text(f"Diff: {filename}", style="bold yellow"))
        self._meta_widget.update(Text(""))
        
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
        
        self._set_body_mode("preview-content")
        self._body_widget.update(diff_text)
    
    def show_error(self, message: str):
        """Display an error message"""
        if not self.is_mounted:
            return

        self._header_widget.update(Text("Preview", style="bold"))
        self._meta_widget.update(Text(""))
        self._set_body_mode("preview-error")
        error_text = Text(f"Error: {message}", style="red")
        self._body_widget.update(error_text)
    
    def show_loading(self, path: str):
        """Show loading indicator"""
        if not self.is_mounted:
            return

        self._header_widget.update(Text("Preview", style="bold"))
        self._meta_widget.update(Text(""))
        self._set_body_mode("preview-content")
        loading_text = Text(f"Loading {path}...", style="yellow")
        self._body_widget.update(loading_text)
    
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
