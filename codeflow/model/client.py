"""OpenAI-compatible API client"""

import asyncio
import json
import random
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator, Callable, Optional
import httpx
import tiktoken
from codeflow.config.settings import RetrySettings

from codeflow import __version__ as _CODEFLOW_VERSION

USER_AGENT = f"codeflow/{_CODEFLOW_VERSION}"


@dataclass
class ModelInfo:
    """Model information from API"""
    id: str
    owned_by: str = "unknown"


@dataclass
class TokenUsage:
    """Token usage reported by a chat completion response."""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0


@dataclass
class StreamChunk:
    """Streaming response chunk"""
    content: str = ""
    reasoning_content: str = ""  # For thinking/reasoning content
    tool_call: Optional[dict] = None
    tool_calls: Optional[list[dict]] = None
    finish_reason: Optional[str] = None
    usage: Optional[TokenUsage] = None


class OpenAIClient:
    """OpenAI-compatible API client"""
    
    def __init__(
        self,
        base_url: str,
        api_key: str,
        retry_settings: Optional[RetrySettings] = None,
        request_params: Optional[dict[str, Any]] = None,
        usage_recorder: Optional[Callable[..., None]] = None,
    ):
        self.base_url = self._normalize_base_url(base_url)
        self.api_key = api_key
        self.current_model: str = ""
        self._client: Optional[httpx.AsyncClient] = None
        self.retry_settings = retry_settings or RetrySettings()
        self.request_params: dict[str, Any] = dict(request_params or {})
        self.usage_recorder = usage_recorder
        self._encoder = tiktoken.get_encoding("cl100k_base")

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
        stream_options_configured = False
        # Forward configured request parameters (temperature, top_p, etc.)
        # without letting them clobber the core protocol fields.
        for key, value in self.request_params.items():
            if key in {"model", "messages", "stream", "tools"}:
                continue
            if key == "stream_options":
                stream_options_configured = True
                if isinstance(value, dict):
                    payload["stream_options"] = dict(value)
                elif value is not None:
                    payload["stream_options"] = value
                continue
            payload[key] = value
        if not stream_options_configured:
            payload["stream_options"] = {"include_usage": True}
        elif isinstance(payload.get("stream_options"), dict):
            payload["stream_options"].setdefault("include_usage", True)
        if tools:
            payload["tools"] = tools

        input_tokens_estimate = self._estimate_request_tokens(messages, tools)
        output_tokens_estimate = 0
        reported_usage: Optional[TokenUsage] = None
        started_at = time.perf_counter()
        completed = False
        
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
                        completed = True
                        break
                    chunk = self._parse_chunk(data_str)
                    if chunk:
                        if chunk.usage is not None:
                            reported_usage = chunk.usage
                        output_tokens_estimate += self._estimate_chunk_output_tokens(chunk)
                        yield chunk
            else:
                completed = True

        if completed:
            self._record_usage(
                model_name=model,
                elapsed_ms=(time.perf_counter() - started_at) * 1000,
                usage=reported_usage,
                fallback_input_tokens=input_tokens_estimate,
                fallback_output_tokens=output_tokens_estimate,
            )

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
            usage = self._parse_usage(data.get("usage"))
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
                finish_reason=finish_reason,
                usage=usage,
            )
        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
            if data_str:
                from codeflow import debug
                debug.log_error(
                    ValueError(data_str),
                    "Dropped malformed SSE chunk",
                )
            return None

    def _parse_usage(self, usage: Any) -> Optional[TokenUsage]:
        if not isinstance(usage, dict):
            return None

        input_tokens = self._int_value(
            usage.get("prompt_tokens", usage.get("input_tokens", 0))
        )
        output_tokens = self._int_value(
            usage.get("completion_tokens", usage.get("output_tokens", 0))
        )
        cached_input_tokens = self._int_value(
            usage.get("cached_prompt_tokens", usage.get("cached_input_tokens", 0))
        )

        for details_key in (
            "prompt_tokens_details",
            "input_tokens_details",
            "input_token_details",
        ):
            details = usage.get(details_key)
            if not isinstance(details, dict):
                continue
            for cache_key in (
                "cached_tokens",
                "cached_input_tokens",
                "cache_read_tokens",
                "cache_read_input_tokens",
            ):
                cached_input_tokens += self._int_value(details.get(cache_key, 0))

        return TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
        )

    @staticmethod
    def _int_value(value: Any) -> int:
        if isinstance(value, bool):
            return 0
        if isinstance(value, (int, float)):
            return int(value)
        return 0

    def _estimate_request_tokens(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
    ) -> int:
        payload = {"messages": messages}
        if tools:
            payload["tools"] = tools
        return len(self._encoder.encode(json.dumps(payload, ensure_ascii=False)))

    def _estimate_text_tokens(self, text: str) -> int:
        if not text:
            return 0
        return len(self._encoder.encode(text))

    def _estimate_chunk_output_tokens(self, chunk: StreamChunk) -> int:
        total = self._estimate_text_tokens(chunk.content)
        total += self._estimate_text_tokens(chunk.reasoning_content)
        if chunk.tool_calls:
            total += self._estimate_text_tokens(
                json.dumps(chunk.tool_calls, ensure_ascii=False)
            )
        elif chunk.tool_call:
            total += self._estimate_text_tokens(
                json.dumps(chunk.tool_call, ensure_ascii=False)
            )
        return total

    def _record_usage(
        self,
        *,
        model_name: str,
        elapsed_ms: float,
        usage: Optional[TokenUsage],
        fallback_input_tokens: int,
        fallback_output_tokens: int,
    ) -> None:
        if self.usage_recorder is None:
            return

        input_tokens = fallback_input_tokens
        output_tokens = fallback_output_tokens
        cached_input_tokens = 0
        if usage is not None:
            input_tokens = usage.input_tokens or fallback_input_tokens
            output_tokens = usage.output_tokens or fallback_output_tokens
            cached_input_tokens = usage.cached_input_tokens

        try:
            self.usage_recorder(
                model_name=model_name,
                elapsed_ms=elapsed_ms,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_input_tokens=cached_input_tokens,
            )
        except Exception:
            from codeflow import debug
            debug.log_error(
                RuntimeError("usage recorder failed"),
                "Unable to record model usage",
            )
    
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
        input_tokens_estimate = self._estimate_request_tokens(messages, tools)
        started_at = time.perf_counter()
        resp = await self.client.post(
            f"{self.base_url}/v1/chat/completions",
            headers=self._auth_headers(),
            json=payload
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or [{}]
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        self._record_usage(
            model_name=model,
            elapsed_ms=(time.perf_counter() - started_at) * 1000,
            usage=self._parse_usage(data.get("usage")),
            fallback_input_tokens=input_tokens_estimate,
            fallback_output_tokens=self._estimate_text_tokens(content),
        )
        return content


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
