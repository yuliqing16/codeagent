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