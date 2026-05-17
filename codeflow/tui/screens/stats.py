"""Context statistics screen"""

import inspect
from typing import Callable, Optional

from textual.screen import Screen
from textual.widgets import Static, DataTable, Button, ProgressBar
from textual.containers import Container, Vertical, Horizontal


class StatsScreen(Screen):
    """Modal screen for displaying context statistics"""
    
    BINDINGS = [
        ("escape", "dismiss", "Close"),
        ("q", "dismiss", "Close"),
        ("r", "refresh", "Refresh"),
    ]
    
    CSS = """
    StatsScreen {
        align: center middle;
    }
    
    #stats-container {
        width: 90;
        max-width: 100;
        height: auto;
        max-height: 40;
        border: thick $primary;
        background: $surface;
        padding: 1 2;
    }
    
    .section-title {
        text-style: bold;
        color: $primary;
        margin-top: 1;
        margin-bottom: 1;
    }
    
    .stat-row {
        height: auto;
        margin-bottom: 1;
    }
    
    .stat-label {
        width: 20;
        color: $text-muted;
    }
    
    .stat-value {
        width: auto;
    }
    
    .progress-container {
        height: auto;
        margin-bottom: 1;
    }
    
    ProgressBar {
        width: 100%;
        margin-top: 1;
    }
    
    DataTable {
        height: auto;
        max-height: 10;
        margin-bottom: 1;
    }
    
    #button-container {
        height: auto;
        align: center middle;
        margin-top: 1;
    }
    
    Button {
        margin: 0 1;
    }
    
    .warning {
        color: $warning;
    }
    
    .error {
        color: $error;
    }
    """
    
    def __init__(self, stats_data: dict, on_refresh: Optional[Callable] = None, **kwargs):
        super().__init__(**kwargs)
        self.stats_data = stats_data
        self._on_refresh = on_refresh
        self._tables_initialized: bool = False
    
    def compose(self):
        with Container(id="stats-container"):
            yield Static("Context Statistics", classes="section-title")
            
            # Basic stats section
            with Vertical(classes="stat-row"):
                yield Static(self._format_basic_stats(), id="basic-stats")
            
            # Usage progress bar
            with Vertical(classes="progress-container"):
                yield Static("Context Usage", classes="section-title")
                yield ProgressBar(total=100, show_eta=False, id="usage-bar")
                yield Static("", id="usage-text")
            
            # Layer details
            yield Static("Layer Details", classes="section-title")
            yield DataTable(id="layer-table", show_header=True, show_row_labels=True)
            
            # Budget allocation
            yield Static("Budget Allocation", classes="section-title")
            yield Static("", id="budget-info")
            
            # File context
            yield Static("File Context", classes="section-title")
            yield DataTable(id="file-table", show_header=True)
            
            # Message summary
            yield Static("Message Summary", classes="section-title")
            yield DataTable(id="message-table", show_header=True, show_row_labels=True)
            
            # Buttons
            with Horizontal(id="button-container"):
                yield Button("Refresh (r)", variant="primary", id="refresh")
                yield Button("Close (Esc)", variant="default", id="close")
    
    def on_mount(self):
        """Populate data on mount"""
        self._update_all_data()
    
    def _update_all_data(self):
        """Update all displayed data"""
        self._update_progress_bar()
        self._populate_layer_table()
        self._update_budget_info()
        self._populate_file_table()
        self._populate_message_table()
    
    def _format_basic_stats(self) -> str:
        """Format basic statistics"""
        basic = self.stats_data["basic"]
        usage = basic["usage_percent"]
        
        # Status indicator
        if basic["needs_compress"]:
            status = "[bold red]NEEDS COMPRESSION[/bold red]"
        elif basic["needs_warn"]:
            status = "[bold yellow]WARNING[/bold yellow]"
        else:
            status = "[bold green]OK[/bold green]"
        
        lines = [
            f"Model: [cyan]{basic['model']}[/cyan]",
            f"Status: {status}",
            f"Tokens: [bold]{basic['total_tokens']:,}[/bold] / {basic['max_tokens']:,} ({usage:.1f}%)",
        ]
        return "\n".join(lines)
    
    def _update_progress_bar(self):
        """Update the progress bar"""
        basic = self.stats_data["basic"]
        usage = basic["usage_percent"]
        
        bar = self.query_one("#usage-bar", ProgressBar)
        bar.remove_class("warning")
        bar.remove_class("error")
        bar.update(progress=usage)
        
        # Update color based on usage
        if basic["needs_compress"]:
            bar.add_class("error")
        elif basic["needs_warn"]:
            bar.add_class("warning")
        
        text = self.query_one("#usage-text", Static)
        text.update(f"{usage:.1f}% used")
    
    def _populate_layer_table(self):
        table = self.query_one("#layer-table", DataTable)
        if not self._tables_initialized:
            table.add_column("Layer", width=15)
            table.add_column("Tokens", width=12)
            table.add_column("Items", width=8)
            table.add_column("% of Total", width=10)
            self._tables_initialized = True
        
        layers = self.stats_data["layers"]
        total = self.stats_data["basic"]["total_tokens"]
        
        for layer_name, layer_data in layers.items():
            tokens = layer_data["tokens"]
            items = layer_data["items"]
            percent = (tokens / total * 100) if total > 0 else 0
            
            # Color code by usage
            if percent > 50:
                label = f"[bold red]{layer_name}[/bold red]"
            elif percent > 30:
                label = f"[yellow]{layer_name}[/yellow]"
            else:
                label = layer_name
            
            table.add_row(
                label,
                f"{tokens:,}",
                str(items),
                f"{percent:.1f}%"
            )
    
    def _update_budget_info(self):
        """Update budget allocation info"""
        budget = self.stats_data["budget"]
        layers = self.stats_data["layers"]
        
        lines = [
            f"• System: Priority (always included)",
            f"• Project Docs: Included with System",
            f"• Project Files: Up to {budget['project_percent']}% of remaining",
            f"• Conversation: Up to {budget['conversation_percent']}% of remaining",
        ]
        
        if layers.get("conversation", {}).get("tokens", 0) > 0:
            lines.append("")
            lines.append("[dim]Note: Conversation is pruned newest-first within budget[/dim]")
        
        info = self.query_one("#budget-info", Static)
        info.update("\n".join(lines))
    
    def _populate_file_table(self):
        table = self.query_one("#file-table", DataTable)
        if not self._tables_initialized:
            table.add_column("File", width=50)
            table.add_column("Tokens", width=12)
            self._tables_initialized = True

        files = self.stats_data.get("files", [])
        
        if not files:
            table.add_row("[dim]No files loaded[/dim]", "-")
            return
        
        # Sort by tokens descending
        sorted_files = sorted(files, key=lambda f: f["tokens"], reverse=True)
        
        for file_info in sorted_files:
            path = file_info["path"]
            tokens = file_info["tokens"]
            
            # Truncate long paths
            if len(path) > 48:
                path = "..." + path[-45:]
            
            table.add_row(path, f"{tokens:,}")
    
    def _populate_message_table(self):
        table = self.query_one("#message-table", DataTable)
        if not self._tables_initialized:
            table.add_column("Type", width=15)
            table.add_column("Count", width=10)
            self._tables_initialized = True
        
        messages = self.stats_data["messages"]
        
        table.add_row("User", str(messages["user"]))
        table.add_row("Assistant", str(messages["assistant"]))
        table.add_row("Tool Calls", str(messages["tool"]))
        table.add_row("[bold]Total[/bold]", f"[bold]{messages['total']}[/bold]")
    
    def on_button_pressed(self, event: Button.Pressed):
        """Handle button presses"""
        if event.button.id == "close":
            self.dismiss()
        elif event.button.id == "refresh":
            self.action_refresh()
    
    async def action_refresh(self):
        """Refresh statistics data"""
        if self._on_refresh is not None:
            self.notify("Refreshing...", timeout=1)
            new_data = self._on_refresh()
            if inspect.isawaitable(new_data):
                new_data = await new_data
            if new_data:
                self.update_stats(new_data)
                self.notify("Refreshed", timeout=1)
        else:
            self.notify("Refresh not available", timeout=1)
    
    def _clear_tables(self):
        for table_id in ("layer-table", "file-table", "message-table"):
            table = self.query_one(f"#{table_id}", DataTable)
            table.clear(columns=True)
        self._tables_initialized = False
    
    def update_stats(self, stats_data: dict):
        """Update stats data and refresh display"""
        self.stats_data = stats_data
        self._clear_tables()
        # Update basic stats text
        basic_static = self.query_one("#basic-stats", Static)
        basic_static.update(self._format_basic_stats())
        self._update_all_data()
