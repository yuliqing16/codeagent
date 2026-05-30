"""Statistics collection for CodeFlow sessions"""

import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ToolCallStats:
    """Statistics for a single tool call"""
    name: str
    call_id: str
    elapsed_ms: float
    is_error: bool = False
    args: dict[str, Any] = field(default_factory=dict)
    result: str = ""

    @property
    def target(self) -> str:
        for key in ("file_path", "path", "command", "pattern", "query", "url", "glob"):
            value = self.args.get(key)
            if value not in (None, ""):
                return str(value)
        return ""


@dataclass
class ModelUsage:
    """Token usage for a model"""
    model_name: str
    request_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    warmup_input_tokens: int = 0
    api_time_ms: float = 0.0


class SessionStats:
    """Collects and manages session statistics"""

    def __init__(self):
        self.start_time: float = time.time()
        self.end_time: Optional[float] = None
        self.tool_calls: list[ToolCallStats] = []
        self.model_usage: dict[str, ModelUsage] = {}
        self._api_start_time: Optional[float] = None
        self._tool_start_times: dict[str, float] = {}

    def start_api_call(self):
        """Start timing an API call"""
        self._api_start_time = time.perf_counter()

    def end_api_call(
        self,
        model_name: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_input_tokens: int = 0,
    ):
        """End timing an API call and record usage"""
        if self._api_start_time is None:
            # Still record usage even if timing wasn't started
            elapsed_ms = 0
        else:
            elapsed_ms = (time.perf_counter() - self._api_start_time) * 1000
            self._api_start_time = None

        self.record_api_call(
            model_name=model_name,
            elapsed_ms=elapsed_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
        )

    def record_api_call(
        self,
        model_name: str,
        elapsed_ms: float,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_input_tokens: int = 0,
    ):
        """Record a completed API request with explicit timing and usage."""
        if model_name not in self.model_usage:
            self.model_usage[model_name] = ModelUsage(model_name=model_name)

        usage = self.model_usage[model_name]
        usage.request_count += 1
        usage.input_tokens += input_tokens
        usage.output_tokens += output_tokens
        usage.cached_input_tokens += cached_input_tokens
        usage.api_time_ms += elapsed_ms

    def record_warmup_call(
        self,
        model_name: str,
        input_tokens: int = 0,
    ):
        """Record a cache warmup request (separate from regular API calls)."""
        if model_name not in self.model_usage:
            self.model_usage[model_name] = ModelUsage(model_name=model_name)
        self.model_usage[model_name].warmup_input_tokens += input_tokens

    def record_tool_call(
        self,
        name: str,
        call_id: str,
        elapsed_ms: float,
        is_error: bool = False,
        args: Optional[dict[str, Any]] = None,
        result: str = "",
    ):
        """Record a completed tool call"""
        self.tool_calls.append(ToolCallStats(
            name=name,
            call_id=call_id,
            elapsed_ms=elapsed_ms,
            is_error=is_error,
            args=dict(args or {}),
            result=result,
        ))

    def finish(self):
        """Mark session as finished"""
        self.end_time = time.time()

    @property
    def total_duration(self) -> float:
        """Total session duration in seconds"""
        end = self.end_time or time.time()
        return end - self.start_time

    @property
    def active_duration(self) -> float:
        """Active time (API time + tool time) in seconds"""
        api_time = sum(u.api_time_ms for u in self.model_usage.values()) / 1000
        tool_time = sum(t.elapsed_ms for t in self.tool_calls) / 1000
        return api_time + tool_time

    @property
    def api_time(self) -> float:
        """Total API time in seconds"""
        return sum(u.api_time_ms for u in self.model_usage.values()) / 1000

    @property
    def tool_time(self) -> float:
        """Total tool execution time in seconds"""
        return sum(t.elapsed_ms for t in self.tool_calls) / 1000

    @property
    def tool_call_count(self) -> int:
        """Total number of tool calls"""
        return len(self.tool_calls)

    @property
    def successful_tool_calls(self) -> int:
        """Number of successful tool calls"""
        return sum(1 for t in self.tool_calls if not t.is_error)

    @property
    def failed_tool_calls(self) -> int:
        """Number of failed tool calls"""
        return sum(1 for t in self.tool_calls if t.is_error)

    @property
    def success_rate(self) -> float:
        """Tool call success rate (0-100)"""
        if not self.tool_calls:
            return 100.0
        return (self.successful_tool_calls / len(self.tool_calls)) * 100

    def _pad_line(self, content: str, total_width: int = 65) -> str:
        """Pad content to fit within the box, accounting for CJK and emoji characters"""
        # Calculate display width
        # CJK chars = 2, emoji (✔✖) = 2, others = 1
        def get_display_width(s):
            width = 0
            for char in s:
                code = ord(char)
                # CJK characters
                if '\u4e00' <= char <= '\u9fff' or '\u3000' <= char <= '\u303f' or '\uff00' <= char <= '\uffef':
                    width += 2
                # Emoji and symbols
                elif char in '✔✖»─':
                    width += 1  # These are actually 1-width in most terminals
                else:
                    width += 1
            return width

        content_width = get_display_width(content)
        # Available width = total_width - 4 (for "│  " and "│")
        available_width = total_width - 4
        padding = available_width - content_width
        if padding < 0:
            padding = 0
        return f"│  {content}{' ' * padding}│"

    def format_report(self) -> str:
        """Generate a formatted summary report"""
        lines = []

        # Header
        lines.append("")
        lines.append("╭───────────────────────────────────────────────────────────────╮")
        lines.append("│                                                               │")
        lines.append("│  CodeFlow CLI已经关闭。再见！                                 │")
        lines.append("│                                                               │")

        # Tool calls summary
        lines.append("│  交互摘要                                                     │")
        success = self.successful_tool_calls
        failed = self.failed_tool_calls
        total = self.tool_call_count
        tool_line = f"工具调用：                  {total} ( ✔ {success} ✖ {failed} )"
        lines.append(self._pad_line(tool_line))

        success_line = f"成功率：                    {self.success_rate:.1f}%"
        lines.append(self._pad_line(success_line))
        lines.append("│                                                               │")

        # Performance
        lines.append("│  性能                                                         │")
        total_dur = self._format_duration(self.total_duration)
        active_dur = self._format_duration(self.active_duration)
        api_dur = self.api_time
        tool_dur = self.tool_time

        total_line = f"总耗时：                    {total_dur}"
        lines.append(self._pad_line(total_line))

        active_line = f"CodeFlow CLI活动时间：      {active_dur}"
        lines.append(self._pad_line(active_line))

        if self.active_duration > 0:
            api_pct = (api_dur / self.active_duration) * 100 if self.active_duration > 0 else 0
            tool_pct = (tool_dur / self.active_duration) * 100 if self.active_duration > 0 else 0
            api_str = f"{api_dur:.1f}s ({api_pct:.1f}%)"
            tool_str = f"{tool_dur:.1f}s ({tool_pct:.1f}%)"
        else:
            api_str = "0.0s (0.0%)"
            tool_str = "0.0s (0.0%)"

        api_line = f"  » API 时间：              {api_str}"
        lines.append(self._pad_line(api_line))

        tool_line = f"  » 工具时间：              {tool_str}"
        lines.append(self._pad_line(tool_line))
        lines.append("│                                                               │")

        # Model usage
        if self.model_usage:
            lines.append("│                                                               │")
            lines.append("│  模型使用情况          请求    输入Token   输出Token   缓存命中  warmupToken│")
            lines.append("│  ─────────────────────────────────────────────────────────────│")

            for usage in self.model_usage.values():
                req = str(usage.request_count)
                inp = f"{usage.input_tokens:,}"
                out = f"{usage.output_tokens:,}"
                cached = f"{usage.cached_input_tokens:,}"
                warmup = f"{usage.warmup_input_tokens:,}"
                name = usage.model_name[:18]  # Limit model name length
                model_line = f"{name:<18}  {req:>4}  {inp:>10}  {out:>9}  {cached:>9}  {warmup:>9}"
                lines.append(self._pad_line(model_line))

        lines.append("│                                                               │")
        lines.append("╰───────────────────────────────────────────────────────────────╯")
        lines.append("")

        return "\n".join(lines)

    def _format_duration(self, seconds: float) -> str:
        """Format duration in human readable form"""
        if seconds < 60:
            return f"{seconds:.1f}s"
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{minutes}m {secs}s"


# Global stats instance for the session
_session_stats: Optional[SessionStats] = None


def get_stats() -> SessionStats:
    """Get or create the global session stats"""
    global _session_stats
    if _session_stats is None:
        _session_stats = SessionStats()
    return _session_stats


def reset_stats():
    """Reset the global session stats"""
    global _session_stats
    _session_stats = SessionStats()
