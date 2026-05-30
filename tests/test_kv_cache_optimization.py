"""Tests for KV cache optimization features."""
import pytest
import httpx
from unittest.mock import MagicMock
from codeflow.model.client import (
    OpenAIClient,
    _parse_retry_after,
    _calculate_backoff,
    _extract_retry_after_from_exception,
)
from codeflow.config.settings import RetrySettings


class TestRetryAfterParsing:
    """Tests for Retry-After header parsing."""

    def test_parse_retry_after_seconds(self):
        """Parse Retry-After header with integer seconds."""
        response = MagicMock(spec=httpx.Response)
        response.headers = {"Retry-After": "42"}
        assert _parse_retry_after(response) == 42

    def test_parse_retry_after_http_date(self):
        """Parse Retry-After header with HTTP-date format."""
        from email.utils import formatdate
        from time import time
        future = time() + 30
        response = MagicMock(spec=httpx.Response)
        response.headers = {"Retry-After": formatdate(future, usegmt=True)}
        result = _parse_retry_after(response)
        assert 29 <= result <= 31

    def test_parse_retry_after_missing_header(self):
        """Return None when no Retry-After header present."""
        response = MagicMock(spec=httpx.Response)
        response.headers = {}
        assert _parse_retry_after(response) is None

    def test_parse_retry_after_invalid_header(self):
        """Return None when Retry-After header is malformed."""
        response = MagicMock(spec=httpx.Response)
        response.headers = {"Retry-After": "not-valid"}
        assert _parse_retry_after(response) is None


class TestExtractRetryAfter:
    """Tests for _extract_retry_after_from_exception helper."""

    def test_extract_from_http_status_error(self):
        """Extracts Retry-After from HTTPStatusError with valid header."""
        response = MagicMock(spec=httpx.Response)
        response.headers = {"Retry-After": "15"}
        err = httpx.HTTPStatusError("429", request=MagicMock(), response=response)
        assert _extract_retry_after_from_exception(err) == 15

    def test_extract_from_non_http_error(self):
        """Returns None for non-HTTPStatusError exceptions."""
        err = ValueError("not an HTTP error")
        assert _extract_retry_after_from_exception(err) is None


class TestSmartBackoff:
    """Tests for smart backoff that prefers Retry-After."""

    def test_backoff_falls_back_to_exponential(self):
        """When no Retry-After header, use exponential backoff."""
        settings = RetrySettings(initial_wait=1.0, max_wait=60.0, jitter=0.0)
        wait = _calculate_backoff(1, settings)
        assert wait == 1.0
        wait = _calculate_backoff(2, settings)
        assert wait == 2.0
        wait = _calculate_backoff(3, settings)
        assert wait == 4.0

    def test_backoff_respects_max_wait(self):
        """Exponential backoff is capped at max_wait."""
        settings = RetrySettings(initial_wait=10.0, max_wait=30.0, jitter=0.0)
        wait = _calculate_backoff(3, settings)
        assert wait == 30.0


class TestCachePing:
    """Tests for cache keepalive ping."""

    def test_cache_ping_method_exists(self):
        """_cache_ping is a method on OpenAIClient."""
        from codeflow.model.client import OpenAIClient
        client = OpenAIClient(
            base_url="https://test.example.com/v1",
            api_key="test-key",
        )
        assert hasattr(client, "_cache_ping")
        assert hasattr(client, "_send_keepalive")


class TestDelayedCompression:
    """Tests for budget-driven delayed compression."""

    def test_micro_compact_age_is_10(self):
        """MICRO_COMPACT_AGE_TURNS should be 10."""
        from codeflow.agent.context import MICRO_COMPACT_AGE_TURNS
        assert MICRO_COMPACT_AGE_TURNS == 10

    def test_compress_threshold_default_is_092(self):
        """Default compress_threshold should be 0.92 not 0.85."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager()
        assert cm.compress_threshold == 0.92

    def test_should_compact_below_threshold(self):
        """_should_compact returns False when ratio < 0.8."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=100000)
        assert cm._should_compact(ratio=0.50) is False

    def test_should_compact_above_threshold(self):
        """_should_compact returns True when ratio >= 0.8."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=100000)
        assert cm._should_compact(ratio=0.85) is True

    def test_should_compact_exact_threshold(self):
        """_should_compact returns True at exactly 0.8."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=100000)
        assert cm._should_compact(ratio=0.80) is True

    def test_should_compact_zero_max_tokens(self):
        """_should_compact handles division by zero gracefully."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=0)
        assert cm._should_compact() is False


class TestCacheWarmup:
    """Tests for compression cache warmup mechanism."""

    def test_warmup_input_tokens_tracked_separately(self):
        """warmup_input_tokens is tracked in ModelUsage."""
        from codeflow.stats import ModelUsage
        mu = ModelUsage(model_name="test")
        assert mu.warmup_input_tokens == 0
        mu.warmup_input_tokens += 15000
        assert mu.warmup_input_tokens == 15000
        assert mu.input_tokens == 0

    def test_invalidate_rendered_cache_sets_warmup_flag(self):
        """_invalidate_rendered_cache sets _needs_warmup to True."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager()
        assert cm._needs_warmup is False
        cm._invalidate_rendered_cache()
        assert cm._needs_warmup is True

    def test_warmup_flag_cleared_after_clear(self):
        """_needs_warmup is reset by _clear_warmup_flag()."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager()
        cm._needs_warmup = True
        cm._clear_warmup_flag()
        assert cm._needs_warmup is False

    def test_clear_resets_warmup_flag(self):
        """clear() resets _needs_warmup."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager()
        cm._needs_warmup = True
        cm.clear()
        assert cm._needs_warmup is False

    def test_warm_cache_method_exists(self):
        """_warm_cache is a method on OpenAIClient."""
        from codeflow.model.client import OpenAIClient
        client = OpenAIClient(
            base_url="https://test.example.com/v1",
            api_key="test-key",
        )
        assert hasattr(client, "_warm_cache")

    def test_record_warmup_call(self):
        """record_warmup_call tracks warmup tokens separately."""
        from codeflow.stats import SessionStats
        stats = SessionStats()
        stats.record_warmup_call(model_name="gpt-4", input_tokens=5000)
        assert "gpt-4" in stats.model_usage
        assert stats.model_usage["gpt-4"].warmup_input_tokens == 5000
        assert stats.model_usage["gpt-4"].input_tokens == 0
        assert stats.model_usage["gpt-4"].request_count == 0

    def test_record_warmup_call_accumulates(self):
        """record_warmup_call accumulates across multiple calls."""
        from codeflow.stats import SessionStats
        stats = SessionStats()
        stats.record_warmup_call(model_name="gpt-4", input_tokens=3000)
        stats.record_warmup_call(model_name="gpt-4", input_tokens=2000)
        assert stats.model_usage["gpt-4"].warmup_input_tokens == 5000


class TestPrefixStructure:
    """Tests for prefix layout (volatile at end for cache stability)."""

    def test_two_system_messages_stable_and_volatile(self):
        """Layout is [system(stable), conversation..., system(volatile)]."""
        from codeflow.agent.context import ContextManager, Message

        cm = ContextManager(max_tokens=100000)
        pending = [Message(role="user", content="test question")]

        messages = cm.build_messages(
            pending_messages=pending,
            extra_system_prompts=["[MODE: Build]"],
        )
        roles = [m["role"] for m in messages]
        system_count = roles.count("system")
        assert system_count == 2, f"Expected 2 system messages, got {system_count}: {roles}"
        # First message is stable prefix
        assert messages[0]["role"] == "system"
        # Last message is volatile
        assert messages[-1]["role"] == "system"

    def test_mode_overlay_in_volatile_at_end(self):
        """Mode overlay appears in the volatile message at the END."""
        from codeflow.agent.context import ContextManager, Message

        cm = ContextManager(max_tokens=100000)
        pending = [Message(role="user", content="test")]

        messages = cm.build_messages(
            pending_messages=pending,
            extra_system_prompts=["[MODE: Build]"],
        )
        volatile_msg = messages[-1]
        assert "[MODE: Build]" in volatile_msg["content"]

    def test_stable_prefix_first_volatile_last(self):
        """Stable prefix is first, volatile is last."""
        from codeflow.agent.context import ContextManager, Message

        cm = ContextManager(max_tokens=100000)
        pending = [Message(role="user", content="hello")]

        messages = cm.build_messages(pending_messages=pending)
        # First is stable prefix (system)
        assert messages[0]["role"] == "system"
        assert "minimal terminal coding harness" in messages[0]["content"]
        # Last is volatile (system, possibly empty)
        assert messages[-1]["role"] == "system"
        # User message is somewhere in the middle
        roles = [m["role"] for m in messages]
        user_idx = roles.index("user")
        assert user_idx > 0, "User message should come after stable prefix"
        assert user_idx < len(messages) - 1, "User message should come before volatile"


class TestIncrementalPlanUpdate:
    """Tests for incremental plan state updates."""

    def test_set_plan_text_noop_when_unchanged(self):
        """set_plan_text does not invalidate cache when text is same."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager()
        cm.set_plan_text("line1\nline2")
        assert cm._rendered_tokens_cache is None
        cm._rendered_tokens_cache = 42  # simulate a cached value
        cm.set_plan_text("line1\nline2")  # same text
        assert cm._rendered_tokens_cache == 42  # cache NOT cleared

    def test_set_plan_text_clears_cache_on_change(self):
        """set_plan_text invalidates cache when text changes."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager()
        cm.set_plan_text("old")
        cm._rendered_tokens_cache = 42
        cm.set_plan_text("new")
        assert cm._rendered_tokens_cache is None


class TestIncrementalMessageBuild:
    """Tests for incremental message construction."""

    def test_reuses_last_rendered_when_no_changes(self):
        """When no destructive changes, build_messages reuses last rendered."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=100000)
        messages1 = cm.build_messages()
        messages2 = cm.build_messages()
        assert messages1 is messages2

    def test_full_rebuild_after_invalidation(self):
        """After _invalidate_rendered_cache, build_messages does full rebuild."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=100000)
        messages1 = cm.build_messages()
        cm._invalidate_rendered_cache()
        messages2 = cm.build_messages()
        assert len(messages1) == len(messages2)

    def test_full_rebuild_with_extra_system_prompts(self):
        """With extra_system_prompts, build_messages always rebuilds."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=100000)
        messages1 = cm.build_messages(extra_system_prompts=["MODE"])
        messages2 = cm.build_messages(extra_system_prompts=["MODE"])
        assert messages1 is not messages2

    def test_cache_cleared_by_set_plan_text(self):
        """set_plan_text (with change) clears last_rendered_messages cache."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=100000)
        cm.build_messages()
        assert cm._last_rendered_messages is not None
        cm.set_plan_text("new plan")
        assert cm._last_rendered_messages is None

    def test_cache_cleared_by_record_fact(self):
        """record_fact clears last_rendered_messages cache."""
        from codeflow.agent.context import ContextManager
        cm = ContextManager(max_tokens=100000)
        cm.build_messages()
        assert cm._last_rendered_messages is not None
        cm.record_fact("file", "test.py", "Write changed")
        assert cm._last_rendered_messages is None