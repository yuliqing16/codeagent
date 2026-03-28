"""Tool call display widget"""

from textual.widgets import Static
from rich.text import Text
from rich.style import Style


class ToolCallWidget(Static):
    """A widget displaying a tool call with status and result"""
    
    DEFAULT_CSS = """
    ToolCallWidget {
        height: auto;
        margin: 0 0 1 0;
        padding: 1;
        background: #0f1723;
        border: round #263244;
    }
    
    ToolCallWidget.running {
        border-left: thick #f0ad4e;
    }
    
    ToolCallWidget.success {
        border-left: thick #5cb85c;
    }
    
    ToolCallWidget.error {
        border-left: thick #d9534f;
    }
    
    ToolCallWidget .header {
        text-style: bold;
        color: #dce6f5;
    }
    
    ToolCallWidget .params {
        color: #8b9bb0;
    }
    
    ToolCallWidget .result {
        color: #cbd5e1;
        margin-top: 1;
    }
    
    ToolCallWidget .expand-hint {
        color: #7c8aa0;
        text-style: italic;
        margin-top: 1;
    }
    
    ToolCallWidget.collapsed .result {
        display: none;
    }
    """
    
    MAX_DISPLAY_LINES = 10
    MAX_DISPLAY_CHARS = 500
    
    # 工具类型分类：读取类工具默认折叠结果
    READ_TOOLS = {"file_read", "list_directory", "file_list"}
    
    def __init__(
        self,
        call_id: str,
        tool_name: str,
        args: dict,
        **kwargs
    ):
        super().__init__(**kwargs)
        self._call_id = call_id
        self._tool_name = tool_name
        self._args = args
        self._status = "running"
        self._result = ""
        self._elapsed_ms = 0.0
        self._truncated = False
        self._display_result = ""
        self._expanded = False
        # 读取类工具默认折叠
        self._collapsed_by_default = tool_name in self.READ_TOOLS
        self.add_class("tool-event")
        
        # Widget references
        self._header_widget: Static | None = None
        self._params_widget: Static | None = None
        self._result_widget: Static | None = None
        self._expand_hint_widget: Static | None = None
    
    @property
    def call_id(self) -> str:
        return self._call_id
    
    @property
    def tool_name(self) -> str:
        return self._tool_name
    
    @property
    def args(self) -> dict:
        return self._args
    
    @property
    def status(self) -> str:
        return self._status
    
    @property
    def result(self) -> str:
        return self._result
    
    @property
    def elapsed_ms(self) -> float:
        return self._elapsed_ms
    
    @property
    def truncated(self) -> bool:
        return self._truncated
    
    def compose(self):
        # Header with tool name and status
        header = self._build_header()
        self._header_widget = Static(header, classes="header")
        yield self._header_widget
        
        # Parameters display
        params_text = self._format_args()
        self._params_widget = Static(params_text, classes="params")
        yield self._params_widget
        
        # Result area (hidden initially)
        self._result_widget = Static("", classes="result")
        self._result_widget.display = False
        yield self._result_widget
        
        # Expand hint (hidden initially)
        self._expand_hint_widget = Static(
            "Press e to expand",
            classes="expand-hint"
        )
        self._expand_hint_widget.display = False
        yield self._expand_hint_widget
        
        # Set initial CSS class
        self.add_class("running")
    
    def _build_header(self) -> Text:
        """Build header text with icon and status"""
        status_icons = {
            "running": "●",
            "success": "●",
            "error": "●"
        }
        status_colors = {
            "running": "#f0ad4e",
            "success": "#5cb85c",
            "error": "#d9534f"
        }
        
        icon = status_icons.get(self._status, "•")
        color = status_colors.get(self._status, "#888888")
        
        header = Text()
        header.append(f"{icon} ", style=Style(color=color))
        header.append("Tool ", style=Style(color="#8b9bb0"))
        header.append(self._tool_name, style="bold #dce6f5")
        
        if self._status == "running":
            header.append(" running", style="dim")
        elif self._elapsed_ms > 0:
            header.append(f" {self._elapsed_ms:.1f}ms", style="dim")
        
        return header
    
    def _format_args(self) -> str:
        """Format arguments for display"""
        if not self._args:
            return ""
        
        parts = []
        for key, value in self._args.items():
            if isinstance(value, str) and len(value) > 50:
                value = value[:47] + "..."
            parts.append(f"{key}={repr(value)}")
        
        return "args  " + ", ".join(parts)
    
    def _truncate_result(self, result: str) -> tuple[str, bool]:
        """Truncate result for display. Returns (truncated_result, was_truncated)"""
        if self._expanded:
            return result, False
        
        lines = result.split("\n")
        if len(lines) > self.MAX_DISPLAY_LINES:
            truncated_lines = lines[:self.MAX_DISPLAY_LINES]
            truncated = "\n".join(truncated_lines)
            if len(truncated) > self.MAX_DISPLAY_CHARS:
                truncated = truncated[:self.MAX_DISPLAY_CHARS] + "..."
            else:
                truncated += f"\n... ({len(lines) - self.MAX_DISPLAY_LINES} more lines)"
            return truncated, True
        
        if len(result) > self.MAX_DISPLAY_CHARS:
            return result[:self.MAX_DISPLAY_CHARS] + "...", True
        
        return result, False
    
    def set_result(self, result: str, elapsed_ms: float, is_error: bool = False):
        """Set the tool call result"""
        self._result = result
        self._elapsed_ms = elapsed_ms
        self._status = "error" if is_error else "success"
        
        # Truncate for display
        self._display_result, self._truncated = self._truncate_result(result)
        
        # Update CSS classes
        self.remove_class("running")
        self.add_class(self._status)
        
        # Update header
        if self._header_widget:
            self._header_widget.update(self._build_header())
        
        # Update result display
        if self._result_widget:
            # 读取类工具且非错误：默认折叠，只显示简要信息
            if self._collapsed_by_default and not is_error:
                self.add_class("collapsed")
                # 显示简要信息
                lines = result.split("\n")
                line_count = len(lines)
                char_count = len(result)
                brief = f"{line_count} lines, {char_count} chars, press e to expand"
                self._result_widget.update(Text(brief, style=Style(color="#666666", italic=True)))
                self._result_widget.display = True
                self._truncated = True
            else:
                self._result_widget.display = True
                result_style = Style(color="#d9534f") if is_error else Style(color="#cccccc")
                self._result_widget.update(Text(self._display_result, style=result_style))
        
        # Show expand hint if truncated
        if self._expand_hint_widget and self._truncated:
            self._expand_hint_widget.display = True
    
    def expand(self):
        """Expand to show full result"""
        self._expanded = True
        self._display_result, self._truncated = self._truncate_result(self._result)
        
        # 移除折叠状态
        self.remove_class("collapsed")
        
        if self._result_widget:
            is_error = self._status == "error"
            result_style = Style(color="#d9534f") if is_error else Style(color="#cccccc")
            self._result_widget.update(Text(self._display_result, style=result_style))
        
        if self._expand_hint_widget:
            self._expand_hint_widget.display = False
