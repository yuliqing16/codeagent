# LLM API Retry Mechanism Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add configurable retry mechanism to OpenAIClient for handling transient LLM API errors.

**Architecture:** Add RetrySettings to the existing configuration system, implement retry logic with exponential backoff + jitter in client.py using tenacity library.

**Tech Stack:** Python, tenacity, httpx, pydantic, pytest

---

### Task 1: Add tenacity dependency

**Files:**
- Modify: `pyproject.toml`

**Step 1: Add tenacity to dependencies**

```toml
# In dependencies section
"tenacity>=8.0.0",
```

**Step 2: Install dependency**

Run: `pip install -e .`
Expected: Successfully installed tenacity

**Step 3: Commit**

```bash
git add pyproject.toml
git commit -m "chore: add tenacity dependency for retry mechanism"
```

---

### Task 2: Add RetrySettings configuration

**Files:**
- Modify: `codeflow/config/settings.py`
- Test: `tests/config/test_settings.py`

**Step 1: Write the failing test**

```python
# tests/config/test_settings.py - add this test

def test_retry_settings_defaults():
    """Test RetrySettings has correct default values"""
    from codeflow.config.settings import RetrySettings
    
    settings = RetrySettings()
    assert settings.max_attempts == 10
    assert settings.initial_wait == 1.0
    assert settings.max_wait == 60.0
    assert settings.jitter == 5.0
    assert settings.retry_on_timeout is True
    assert settings.retry_on_429 is True
    assert settings.retry_on_5xx is True
    assert settings.retry_on_network is True


def test_settings_includes_retry():
    """Test Settings includes retry configuration"""
    from codeflow.config.settings import Settings
    
    settings = Settings()
    assert hasattr(settings, 'retry')
    assert settings.retry.max_attempts == 10
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/config/test_settings.py -v`
Expected: FAIL with "cannot import name 'RetrySettings'"

**Step 3: Add RetrySettings class to settings.py**

```python
# codeflow/config/settings.py - add after AgentSettings class

class RetrySettings(BaseModel):
    """Retry configuration for API calls"""
    max_attempts: int = 10
    initial_wait: float = 1.0
    max_wait: float = 60.0
    jitter: float = 5.0
    retry_on_timeout: bool = True
    retry_on_429: bool = True
    retry_on_5xx: bool = True
    retry_on_network: bool = True
```

**Step 4: Add retry field to Settings class**

```python
# codeflow/config/settings.py - update Settings class

class Settings(BaseModel):
    model: ModelSettings = Field(default_factory=ModelSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)
    tools: ToolSettings = Field(default_factory=ToolSettings)
    ui: UISettings = Field(default_factory=UISettings)
    subagent: SubAgentSettings = Field(default_factory=SubAgentSettings)
    retry: RetrySettings = Field(default_factory=RetrySettings)
```

**Step 5: Update DEFAULT_CONFIG string**

```python
# codeflow/config/settings.py - add to DEFAULT_CONFIG

DEFAULT_CONFIG = """# CodeFlow Configuration
model:
  base_url: https://api.openai.com/v1
  api_key: ${OPENAI_API_KEY}
  current_model: ""

agent:
  max_context_tokens: 100000
  auto_compress: true
  require_tool_confirm: false

tools:
  shell:
    timeout: 30
    blocked_commands:
      - "rm -rf /"
      - "mkfs"

ui:
  theme: dark
  show_preview: true

subagent:
  max_concurrent: 3
  default_timeout: 300

retry:
  max_attempts: 10
  initial_wait: 1.0
  max_wait: 60.0
  jitter: 5.0
  retry_on_timeout: true
  retry_on_429: true
  retry_on_5xx: true
  retry_on_network: true
"""
```

**Step 6: Run test to verify it passes**

Run: `pytest tests/config/test_settings.py -v`
Expected: PASS

**Step 7: Commit**

```bash
git add codeflow/config/settings.py tests/config/test_settings.py
git commit -m "feat: add RetrySettings configuration"
```

---

### Task 3: Implement retry logic in OpenAIClient

**Files:**
- Modify: `codeflow/model/client.py`
- Test: `tests/model/test_client.py`

**Step 1: Write failing test for timeout retry**

```python
# tests/model/test_client.py - add these tests

import pytest
import httpx
from unittest.mock import AsyncMock, patch, MagicMock
from codeflow.model.client import OpenAIClient
from codeflow.config.settings import RetrySettings


class TestRetryMechanism:
    """Tests for API retry mechanism"""

    @pytest.mark.asyncio
    async def test_timeout_triggers_retry(self):
        """Test that timeout exception triggers retry"""
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=3, initial_wait=0.1, jitter=0)
        
        call_count = 0
        
        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise httpx.TimeoutException("timeout")
            # Success on 3rd attempt
            yield type('StreamChunk', (), {'content': 'success', 'reasoning_content': '', 'tool_call': None, 'finish_reason': None})()
        
        client._stream_internal = mock_stream
        
        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)
        
        assert call_count == 3
        assert len(chunks) == 1
        await client.close()

    @pytest.mark.asyncio
    async def test_max_attempts_exceeded_raises(self):
        """Test that exceeding max attempts raises the last exception"""
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=2, initial_wait=0.1, jitter=0)
        
        async def mock_stream(*args, **kwargs):
            raise httpx.TimeoutException("timeout")
        
        client._stream_internal = mock_stream
        
        with pytest.raises(httpx.TimeoutException):
            async for _ in client.stream([]):
                pass
        
        await client.close()

    @pytest.mark.asyncio
    async def test_non_retryable_error_raises_immediately(self):
        """Test that non-retryable errors raise immediately"""
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=3, retry_on_timeout=False)
        
        call_count = 0
        
        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            raise httpx.TimeoutException("timeout")
        
        client._stream_internal = mock_stream
        
        with pytest.raises(httpx.TimeoutException):
            async for _ in client.stream([]):
                pass
        
        assert call_count == 1  # No retry
        await client.close()
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/model/test_client.py::TestRetryMechanism -v`
Expected: FAIL with "AttributeError: 'OpenAIClient' object has no attribute 'retry_settings'"

**Step 3: Add retry imports and settings to client.py**

```python
# codeflow/model/client.py - add imports at top

import asyncio
import random
from dataclasses import dataclass
from typing import AsyncIterator, Optional
import httpx
from codeflow.config.settings import RetrySettings
```

**Step 4: Update OpenAIClient __init__**

```python
# codeflow/model/client.py - update OpenAIClient class

class OpenAIClient:
    """OpenAI-compatible API client"""
    
    def __init__(
        self, 
        base_url: str, 
        api_key: str,
        retry_settings: Optional[RetrySettings] = None
    ):
        self.base_url = self._normalize_base_url(base_url)
        self.api_key = api_key
        self.current_model: str = ""
        self._client: Optional[httpx.AsyncClient] = None
        self.retry_settings = retry_settings or RetrySettings()
```

**Step 5: Add retry helper functions**

```python
# codeflow/model/client.py - add after OpenAIClient class definition

def _should_retry(exception: Exception, settings: RetrySettings) -> bool:
    """Check if exception should trigger retry"""
    if settings.retry_on_timeout and isinstance(exception, httpx.TimeoutException):
        return True
    if settings.retry_on_network and isinstance(exception, (
        httpx.ConnectError, 
        httpx.ReadError, 
        httpx.WriteError,
        httpx.ConnectTimeout,
        httpx.ReadTimeout,
        httpx.WriteTimeout,
    )):
        return True
    if isinstance(exception, httpx.HTTPStatusError):
        status = exception.response.status_code
        if settings.retry_on_429 and status == 429:
            return True
        if settings.retry_on_5xx and 500 <= status < 600:
            return True
    return False


def _calculate_backoff(attempt: int, settings: RetrySettings) -> float:
    """Calculate exponential backoff with jitter"""
    wait = settings.initial_wait * (2 ** (attempt - 1))
    wait = min(wait, settings.max_wait)
    jitter = random.uniform(0, settings.jitter)
    return wait + jitter
```

**Step 6: Refactor stream method for retry support**

```python
# codeflow/model/client.py - replace stream method

    async def _stream_internal(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None
    ) -> AsyncIterator[StreamChunk]:
        """Internal stream method without retry logic"""
        model = model or self.current_model
        if not model:
            raise ValueError("No model selected")
        
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
        
        async with self.client.stream(
            "POST",
            f"{self.base_url}/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    chunk = self._parse_chunk(data_str)
                    if chunk:
                        yield chunk

    async def stream(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None
    ) -> AsyncIterator[StreamChunk]:
        """Stream chat completion with retry support"""
        attempts = 0
        last_exception: Optional[Exception] = None
        
        while attempts < self.retry_settings.max_attempts:
            try:
                async for chunk in self._stream_internal(messages, tools, model):
                    yield chunk
                return  # Success
            except Exception as e:
                if not _should_retry(e, self.retry_settings):
                    raise
                last_exception = e
                attempts += 1
                if attempts < self.retry_settings.max_attempts:
                    wait_time = _calculate_backoff(attempts, self.retry_settings)
                    await asyncio.sleep(wait_time)
        
        # All retries exhausted
        if last_exception:
            raise last_exception
```

**Step 7: Run test to verify it passes**

Run: `pytest tests/model/test_client.py::TestRetryMechanism -v`
Expected: PASS

**Step 8: Commit**

```bash
git add codeflow/model/client.py tests/model/test_client.py
git commit -m "feat: implement retry mechanism for OpenAIClient"
```

---

### Task 4: Add tests for all retry scenarios

**Files:**
- Modify: `tests/model/test_client.py`

**Step 1: Add 429 retry test**

```python
# tests/model/test_client.py - add to TestRetryMechanism class

    @pytest.mark.asyncio
    async def test_429_triggers_retry(self):
        """Test that HTTP 429 triggers retry"""
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=3, initial_wait=0.1, jitter=0)
        
        call_count = 0
        
        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                # Simulate 429 response
                response = MagicMock()
                response.status_code = 429
                raise httpx.HTTPStatusError("rate limited", request=MagicMock(), response=response)
            yield type('StreamChunk', (), {'content': 'success', 'reasoning_content': '', 'tool_call': None, 'finish_reason': None})()
        
        client._stream_internal = mock_stream
        
        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)
        
        assert call_count == 2
        await client.close()
```

**Step 2: Add 5xx retry test**

```python
# tests/model/test_client.py - add to TestRetryMechanism class

    @pytest.mark.asyncio
    async def test_5xx_triggers_retry(self):
        """Test that HTTP 5xx triggers retry"""
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=3, initial_wait=0.1, jitter=0)
        
        call_count = 0
        
        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                response = MagicMock()
                response.status_code = 503
                raise httpx.HTTPStatusError("service unavailable", request=MagicMock(), response=response)
            yield type('StreamChunk', (), {'content': 'success', 'reasoning_content': '', 'tool_call': None, 'finish_reason': None})()
        
        client._stream_internal = mock_stream
        
        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)
        
        assert call_count == 2
        await client.close()
```

**Step 3: Add network error retry test**

```python
# tests/model/test_client.py - add to TestRetryMechanism class

    @pytest.mark.asyncio
    async def test_network_error_triggers_retry(self):
        """Test that network error triggers retry"""
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=3, initial_wait=0.1, jitter=0)
        
        call_count = 0
        
        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise httpx.ConnectError("connection failed", request=MagicMock())
            yield type('StreamChunk', (), {'content': 'success', 'reasoning_content': '', 'tool_call': None, 'finish_reason': None})()
        
        client._stream_internal = mock_stream
        
        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)
        
        assert call_count == 2
        await client.close()
```

**Step 4: Add backoff calculation test**

```python
# tests/model/test_client.py - add to TestRetryMechanism class

    def test_backoff_calculation(self):
        """Test exponential backoff calculation"""
        from codeflow.model.client import _calculate_backoff
        
        settings = RetrySettings(initial_wait=1.0, max_wait=60.0, jitter=0)
        
        # Force jitter to 0 by mocking random
        with patch('random.uniform', return_value=0):
            assert _calculate_backoff(1, settings) == 1.0   # 1 * 2^0
            assert _calculate_backoff(2, settings) == 2.0   # 1 * 2^1
            assert _calculate_backoff(3, settings) == 4.0   # 1 * 2^2
            assert _calculate_backoff(7, settings) == 60.0  # capped at max_wait
```

**Step 5: Run all tests**

Run: `pytest tests/model/test_client.py::TestRetryMechanism -v`
Expected: All PASS

**Step 6: Commit**

```bash
git add tests/model/test_client.py
git commit -m "test: add comprehensive retry mechanism tests"
```

---

### Task 5: Run full test suite and verify

**Step 1: Run all tests**

Run: `pytest tests/ -v`
Expected: All PASS

**Step 2: Verify application starts**

Run: `python3 -m codeflow --help` or check import
Expected: No errors

**Step 3: Final commit (if any changes)**

```bash
git status
# If clean, no action needed
```

---

## Summary

| Task | Description |
|------|-------------|
| 1 | Add tenacity dependency |
| 2 | Add RetrySettings configuration |
| 3 | Implement retry logic in OpenAIClient |
| 4 | Add comprehensive tests |
| 5 | Verify all tests pass |
