"""Tests for stats module"""

import time
import pytest
from codeflow.stats import SessionStats, ToolCallStats, ModelUsage, get_stats, reset_stats


class TestSessionStats:
    """Test SessionStats functionality"""

    def test_initial_state(self):
        """Test initial state of SessionStats"""
        stats = SessionStats()
        assert stats.tool_call_count == 0
        assert stats.successful_tool_calls == 0
        assert stats.failed_tool_calls == 0
        assert stats.success_rate == 100.0
        assert stats.total_duration >= 0
        assert stats.active_duration == 0.0
        assert stats.api_time == 0.0
        assert stats.tool_time == 0.0

    def test_record_tool_call(self):
        """Test recording tool calls"""
        stats = SessionStats()
        stats.record_tool_call(
            "read_file",
            "call_1",
            150.5,
            is_error=False,
            args={"file_path": "/tmp/app.py"},
            result="line 1\nline 2",
        )

        assert stats.tool_call_count == 1
        assert stats.successful_tool_calls == 1
        assert stats.failed_tool_calls == 0
        assert stats.success_rate == 100.0
        assert stats.tool_time == 0.1505
        assert stats.tool_calls[0].args == {"file_path": "/tmp/app.py"}
        assert stats.tool_calls[0].result == "line 1\nline 2"
        assert stats.tool_calls[0].target == "/tmp/app.py"

    def test_record_failed_tool_call(self):
        """Test recording failed tool calls"""
        stats = SessionStats()
        stats.record_tool_call("read_file", "call_1", 150.5, is_error=True)

        assert stats.tool_call_count == 1
        assert stats.successful_tool_calls == 0
        assert stats.failed_tool_calls == 1
        assert stats.success_rate == 0.0

    def test_record_multiple_tool_calls(self):
        """Test recording multiple tool calls"""
        stats = SessionStats()
        stats.record_tool_call("read_file", "call_1", 100.0, is_error=False)
        stats.record_tool_call("write_file", "call_2", 200.0, is_error=False)
        stats.record_tool_call("shell", "call_3", 50.0, is_error=True)

        assert stats.tool_call_count == 3
        assert stats.successful_tool_calls == 2
        assert stats.failed_tool_calls == 1
        assert abs(stats.success_rate - 66.67) < 0.1
        assert stats.tool_time == 0.35

    def test_api_call_timing(self):
        """Test API call timing"""
        stats = SessionStats()
        stats.start_api_call()
        time.sleep(0.01)  # Small delay
        stats.end_api_call(
            "gpt-4",
            input_tokens=100,
            output_tokens=50,
            cached_input_tokens=25,
        )

        assert stats.api_time > 0
        usage = stats.model_usage["gpt-4"]
        assert usage.request_count == 1
        assert usage.input_tokens == 100
        assert usage.output_tokens == 50
        assert usage.cached_input_tokens == 25

    def test_multiple_api_calls(self):
        """Test multiple API calls to same model"""
        stats = SessionStats()
        stats.start_api_call()
        stats.end_api_call("gpt-4", input_tokens=100, output_tokens=50)
        stats.start_api_call()
        stats.end_api_call("gpt-4", input_tokens=200, output_tokens=100)

        usage = stats.model_usage["gpt-4"]
        assert usage.request_count == 2
        assert usage.input_tokens == 300
        assert usage.output_tokens == 150
        assert usage.cached_input_tokens == 0

    def test_record_api_call_accumulates_cached_input_tokens(self):
        stats = SessionStats()

        stats.record_api_call(
            "gpt-4",
            elapsed_ms=25.0,
            input_tokens=1000,
            output_tokens=100,
            cached_input_tokens=600,
        )
        stats.record_api_call(
            "gpt-4",
            elapsed_ms=75.0,
            input_tokens=500,
            output_tokens=50,
            cached_input_tokens=200,
        )

        usage = stats.model_usage["gpt-4"]
        assert usage.request_count == 2
        assert usage.input_tokens == 1500
        assert usage.output_tokens == 150
        assert usage.cached_input_tokens == 800
        assert usage.api_time_ms == 100.0

    def test_finish(self):
        """Test finishing session"""
        stats = SessionStats()
        time.sleep(0.01)
        stats.finish()

        assert stats.end_time is not None
        assert stats.total_duration > 0

    def test_format_duration(self):
        """Test duration formatting"""
        stats = SessionStats()
        assert stats._format_duration(45.5) == "45.5s"
        assert stats._format_duration(90) == "1m 30s"
        assert stats._format_duration(3665) == "61m 5s"

    def test_format_report(self):
        """Test report formatting"""
        stats = SessionStats()
        stats.record_tool_call("read_file", "call_1", 150.0, is_error=False)
        stats.record_tool_call("shell", "call_2", 50.0, is_error=True)
        stats.start_api_call()
        stats.end_api_call("gpt-4", input_tokens=1000, output_tokens=500)
        stats.finish()

        report = stats.format_report()
        assert "CodeFlow CLI已经关闭" in report
        assert "工具调用：" in report
        assert "成功率：" in report
        assert "总耗时：" in report
        assert "API 时间：" in report
        assert "工具时间：" in report
        assert "缓存命中" in report
        assert "gpt-4" in report


class TestGlobalStats:
    """Test global stats functions"""

    def test_get_stats_creates_instance(self):
        """Test get_stats creates new instance"""
        reset_stats()
        stats = get_stats()
        assert isinstance(stats, SessionStats)

    def test_get_stats_returns_same_instance(self):
        """Test get_stats returns same instance"""
        reset_stats()
        stats1 = get_stats()
        stats2 = get_stats()
        assert stats1 is stats2

    def test_reset_stats_creates_new_instance(self):
        """Test reset_stats creates new instance"""
        reset_stats()
        stats1 = get_stats()
        stats1.record_tool_call("test", "call_1", 100.0)
        reset_stats()
        stats2 = get_stats()
        assert stats1 is not stats2
        assert stats2.tool_call_count == 0


class TestModelUsage:
    """Test ModelUsage dataclass"""

    def test_model_usage_defaults(self):
        """Test ModelUsage default values"""
        usage = ModelUsage(model_name="gpt-4")
        assert usage.model_name == "gpt-4"
        assert usage.request_count == 0
        assert usage.input_tokens == 0
        assert usage.output_tokens == 0
        assert usage.cached_input_tokens == 0
        assert usage.api_time_ms == 0.0


class TestToolCallStats:
    """Test ToolCallStats dataclass"""

    def test_tool_call_stats_creation(self):
        """Test ToolCallStats creation"""
        stats = ToolCallStats(
            name="read_file",
            call_id="call_1",
            elapsed_ms=150.5,
            is_error=False
        )
        assert stats.name == "read_file"
        assert stats.call_id == "call_1"
        assert stats.elapsed_ms == 150.5
        assert stats.is_error is False

    def test_tool_call_stats_target_prefers_command(self):
        stats = ToolCallStats(
            name="Bash",
            call_id="call_2",
            elapsed_ms=1.0,
            args={"command": "pytest tests/ -q"},
        )

        assert stats.target == "pytest tests/ -q"
