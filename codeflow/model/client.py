"""OpenAI-compatible API client"""

import asyncio
import json
import random
from dataclasses import dataclass
from typing import Any, AsyncIterator, Optional
import httpx
from codeflow.config.settings import RetrySettings

from codeflow import __version__ as _CODEFLOW_VERSION

USER_AGENT = f"codeflow/{_CODEFLOW_VERSION}"


@dataclass
class ModelInfo:
    """Model information from API"""
    id: str
    owned_by: str = "unknown"


@dataclass
class StreamChunk:
    """Streaming response chunk"""
    content: str = ""
    reasoning_content: str = ""  # For thinking/reasoning content
    tool_call: Optional[dict] = None
    tool_calls: Optional[list[dict]] = None
    finish_reason: Optional[str] = None


class OpenAIClient:
    """OpenAI-compatible API client"""
    
    def __init__(
        self,
        base_url: str,
        api_key: str,
        retry_settings: Optional[RetrySettings] = None,
        request_params: Optional[dict[str, Any]] = None,
    ):
        self.base_url = self._normalize_base_url(base_url)
        self.api_key = api_key
        self.current_model: str = ""
        self._client: Optional[httpx.AsyncClient] = None
        self.retry_settings = retry_settings or RetrySettings()
        self.request_params: dict[str, Any] = dict(request_params or {})

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": USER_AGENT,
        }
    
    def _normalize_base_url(self, url: str) -> str:
        url = url.rstrip("/")
        if url.endswith("/v1") and url.count("/") <= 3:
            url = url[:-3]
        return url
    
    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            # Set read_timeout to handle stalled API responses
            # This prevents infinite waiting when server sends data but then stalls
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    timeout=120.0,  # Global timeout
                    connect=30.0,   # Connection timeout
                    read=60.0,      # Read timeout (between chunks)
                    write=30.0,     # Write timeout
                    pool=10.0       # Pool acquisition timeout
                )
            )
        return self._client
    
    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None
    
    async def list_models(self) -> list[ModelInfo]:
        """Fetch available models from API"""
        resp = await self.client.get(
            f"{self.base_url}/v1/models",
            headers=self._auth_headers(),
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            ModelInfo(id=m["id"], owned_by=m.get("owned_by", "unknown"))
            for m in data.get("data", [])
        ]
    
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
        
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        # Forward configured request parameters (temperature, top_p, etc.)
        # without letting them clobber the core protocol fields.
        for key, value in self.request_params.items():
            if key in {"model", "messages", "stream", "tools"}:
                continue
            payload[key] = value
        if tools:
            payload["tools"] = tools
        
        async with self.client.stream(
            "POST",
            f"{self.base_url}/v1/chat/completions",
            headers=self._auth_headers(),
            json=payload
        ) as resp:
            if resp.status_code >= 400:
                error_body = (await resp.aread()).decode("utf-8", errors="replace")
                from codeflow import debug
                debug.log_error(
                    httpx.HTTPStatusError(
                        f"HTTP {resp.status_code}: {error_body}",
                        request=resp.request,
                        response=resp,
                    ),
                    f"API error {resp.status_code} on {self.base_url}/v1/chat/completions",
                )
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
        attempts = 0
        last_exception: Optional[Exception] = None
        emitted = [False]

        while attempts < self.retry_settings.max_attempts:
            try:
                async for chunk in self._stream_internal(messages, tools, model):
                    emitted[0] = True
                    yield chunk
                return
            except Exception as e:
                if emitted[0]:
                    raise
                if not _should_retry(e, self.retry_settings):
                    raise
                last_exception = e
                attempts += 1
                if attempts < self.retry_settings.max_attempts:
                    wait_time = _calculate_backoff(attempts, self.retry_settings)
                    await asyncio.sleep(wait_time)

        if last_exception:
            raise last_exception
    
    def _parse_chunk(self, data_str: str) -> Optional[StreamChunk]:
        """Parse SSE chunk into StreamChunk"""
        try:
            data = json.loads(data_str)
            # Handle null values from API: use or instead of .get default
            # because .get(key, default) returns None when key exists but value is null
            choices = data.get("choices") or [{}]
            delta = choices[0].get("delta") or {}
            content = delta.get("content") or ""
            # Support multiple possible field names for reasoning/thinking content
            reasoning_content = (
                delta.get("reasoning_content") or
                delta.get("thinking") or
                delta.get("thought") or
                ""
            )
            tool_calls = delta.get("tool_calls")
            finish_reason = choices[0].get("finish_reason")
            
            tool_call = None
            parsed_tool_calls = None
            if tool_calls:
                parsed_tool_calls = []
                for tc in tool_calls:
                    func = tc.get("function") or {}
                    parsed_tool_calls.append({
                        "id": tc.get("id"),
                        "index": tc.get("index", 0),
                        "name": func.get("name"),
                        "arguments": func.get("arguments", "")
                    })
                tool_call = parsed_tool_calls[0]
            
            return StreamChunk(
                content=content,
                reasoning_content=reasoning_content,
                tool_call=tool_call,
                tool_calls=parsed_tool_calls,
                finish_reason=finish_reason
            )
        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
            if data_str:
                from codeflow import debug
                debug.log_error(
                    ValueError(data_str),
                    "Dropped malformed SSE chunk",
                )
            return None
    
    async def complete(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None
    ) -> str:
        """Non-streaming completion"""
        model = model or self.current_model
        if not model:
            raise ValueError("No model selected")
        
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
        }
        for key, value in self.request_params.items():
            if key in {"model", "messages", "stream", "tools"}:
                continue
            payload[key] = value
        if tools:
            payload["tools"] = tools
        
        resp = await self.client.post(
            f"{self.base_url}/v1/chat/completions",
            headers=self._auth_headers(),
            json=payload
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or [{}]
        message = choices[0].get("message") or {}
        return message.get("content") or ""


def _should_retry(exception: Exception, settings: RetrySettings) -> bool:
    """Check if exception should trigger retry"""
    if settings.retry_on_timeout and isinstance(exception, httpx.TimeoutException):
        return True
    if settings.retry_on_network and isinstance(exception, (
        httpx.ConnectError,
        httpx.ReadError,
        httpx.WriteError,
        httpx.RemoteProtocolError,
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
