"""OpenAI-compatible API client"""

import asyncio
import json
import random
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator, Callable, Optional
import httpx
from codeflow.config.settings import ModelEndpointSettings, RetrySettings

from codeflow import __version__ as _CODEFLOW_VERSION

USER_AGENT = f"codeflow/{_CODEFLOW_VERSION}"


@dataclass
class ModelInfo:
    """Model information from API"""
    id: str
    owned_by: str = "unknown"
    endpoint_id: str = ""
    endpoint_name: str = ""
    raw_id: str = ""
    protocol: str = "chat"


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
        endpoints: Optional[list[ModelEndpointSettings]] = None,
        current_endpoint: str = "default",
    ):
        self.base_url = self._normalize_base_url(base_url)
        self.api_key = api_key
        self._current_model: str = ""
        self._client: Optional[httpx.AsyncClient] = None
        self.retry_settings = retry_settings or RetrySettings()
        self.request_params: dict[str, Any] = dict(request_params or {})
        self.usage_recorder = usage_recorder
        self._encoder = None  # Lazy-loaded after SSL env is configured
        self.endpoints: list[ModelEndpointSettings] = []
        self.current_endpoint = current_endpoint or "default"
        self.configure_endpoints(
            endpoints
            or [
                ModelEndpointSettings(
                    id=self.current_endpoint,
                    name="Default",
                    base_url=base_url,
                    api_key=api_key,
                    protocol="chat",
                    request_params=dict(request_params or {}),
                )
            ],
            current_endpoint=self.current_endpoint,
        )

    @property
    def current_model(self) -> str:
        return self._current_model

    @current_model.setter
    def current_model(self, value: str | None) -> None:
        self._current_model = value or ""
        endpoint_id, _model_id = self._split_model_reference(self._current_model)
        if endpoint_id:
            self.set_current_endpoint(endpoint_id)

    @property
    def encoder(self):
        """Lazy-load tiktoken encoder after SSL env vars are configured."""
        if self._encoder is None:
            from codeflow.config.ssl_config import apply_tiktoken_env
            apply_tiktoken_env()
            import tiktoken
            self._encoder = tiktoken.get_encoding("cl100k_base")
        return self._encoder

    def configure_endpoints(
        self,
        endpoints: list[ModelEndpointSettings],
        current_endpoint: str = "default",
    ) -> None:
        self.endpoints = [
            endpoint.model_copy(
                update={"base_url": self._normalize_base_url(endpoint.base_url)}
            )
            for endpoint in endpoints
        ]
        if current_endpoint:
            self.current_endpoint = current_endpoint
        active = self.endpoint_by_id(self.current_endpoint)
        if (active is None or not active.enabled) and self.endpoints:
            enabled = next(
                (endpoint for endpoint in self.endpoints if endpoint.enabled),
                None,
            )
            self.current_endpoint = (enabled or self.endpoints[0]).id
        self._apply_active_endpoint()

    def set_current_endpoint(self, endpoint_id: str) -> None:
        endpoint = self.endpoint_by_id(endpoint_id)
        if endpoint is None:
            return
        if not endpoint.enabled and self.enabled_endpoints():
            return
        self.current_endpoint = endpoint_id
        self._apply_active_endpoint()

    def endpoint_by_id(self, endpoint_id: str) -> Optional[ModelEndpointSettings]:
        return next((endpoint for endpoint in self.endpoints if endpoint.id == endpoint_id), None)

    def enabled_endpoints(self) -> list[ModelEndpointSettings]:
        return [endpoint for endpoint in self.endpoints if endpoint.enabled]

    def active_endpoint(self) -> Optional[ModelEndpointSettings]:
        active = self.endpoint_by_id(self.current_endpoint)
        if active is not None and (active.enabled or not self.enabled_endpoints()):
            return active
        enabled = next((endpoint for endpoint in self.endpoints if endpoint.enabled), None)
        return enabled or (self.endpoints[0] if self.endpoints else None)

    def _apply_active_endpoint(self) -> None:
        endpoint = self.active_endpoint()
        if endpoint is None:
            return
        self.base_url = self._normalize_base_url(endpoint.base_url)
        self.api_key = endpoint.api_key

    def _auth_headers(self, api_key: Optional[str] = None) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key if api_key is None else api_key}",
            "User-Agent": USER_AGENT,
        }
    
    @staticmethod
    def _normalize_base_url(url: str) -> str:
        """Strip trailing slash and trailing ``/v1`` so that path segments can be
        appended consistently (e.g. ``{base}/v1/models``, ``{base}/v1/chat/completions``).

        Users commonly configure ``base_url`` as ``https://host/v1`` or
        ``https://host/v1/`` – both should normalise to ``https://host``.
        """
        url = url.rstrip("/")
        if url.endswith("/v1"):
            url = url[:-3]
        return url
    
    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            from codeflow.config.ssl_config import get_httpx_verify
            # Set read_timeout to handle stalled API responses
            # This prevents infinite waiting when server sends data but then stalls
            self._client = httpx.AsyncClient(
                verify=get_httpx_verify(),
        timeout=httpx.Timeout(
            timeout=300.0,  # Global timeout (5 min)
            connect=30.0,   # Connection timeout
            read=120.0,     # Read timeout (between chunks) — generous for long-thinking models
            write=30.0,     # Write timeout
            pool=10.0       # Pool acquisition timeout
        ),
            )
        return self._client
    
    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None

    def _request_params_for(self, endpoint: ModelEndpointSettings) -> dict[str, Any]:
        params = dict(self.request_params or {})
        params.update(endpoint.request_params or {})
        return params

    def _split_model_reference(self, model: str) -> tuple[str | None, str]:
        if "/" not in (model or ""):
            return None, model or ""
        endpoint_id, raw_model = model.split("/", 1)
        if self.endpoint_by_id(endpoint_id) is None:
            return None, model
        return endpoint_id, raw_model

    def _resolve_endpoint_and_model(
        self,
        model: Optional[str] = None,
    ) -> tuple[ModelEndpointSettings, str, str]:
        selected_model = model or self.current_model
        if not selected_model:
            raise ValueError("No model selected")

        endpoint_id, raw_model = self._split_model_reference(selected_model)
        endpoint = self.endpoint_by_id(endpoint_id) if endpoint_id else self.active_endpoint()
        if endpoint is not None and not endpoint.enabled and self.enabled_endpoints():
            endpoint = self.active_endpoint()
            raw_model = endpoint.default_model if endpoint and endpoint.default_model else raw_model
            selected_model = (
                self._model_list_reference(endpoint, raw_model, prefix=True)
                if endpoint and raw_model
                else raw_model
            )
        if endpoint is None:
            raise ValueError("No model endpoint selected")
        if endpoint_id:
            self.set_current_endpoint(endpoint_id)
        return endpoint, raw_model, selected_model

    def _model_list_reference(
        self,
        endpoint: ModelEndpointSettings,
        model_id: str,
        *,
        prefix: bool,
    ) -> str:
        if prefix:
            return f"{endpoint.id}/{model_id}"
        return model_id

    async def _list_models_for_endpoint(
        self,
        endpoint: ModelEndpointSettings,
        *,
        prefix: bool,
    ) -> list[ModelInfo]:
        base_url = self._normalize_base_url(endpoint.base_url)
        resp = await self.client.get(
            f"{base_url}/v1/models",
            headers=self._auth_headers(endpoint.api_key),
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            ModelInfo(
                id=self._model_list_reference(endpoint, m["id"], prefix=prefix),
                owned_by=m.get("owned_by", "unknown"),
                endpoint_id=endpoint.id,
                endpoint_name=endpoint.name,
                raw_id=m["id"],
                protocol=endpoint.protocol,
            )
            for m in data.get("data", [])
            if isinstance(m, dict) and m.get("id")
        ]
    
    async def list_models(self) -> list[ModelInfo]:
        """Fetch available models from every enabled endpoint."""
        endpoints = self.enabled_endpoints()
        if not endpoints and self.active_endpoint() is not None:
            endpoints = [self.active_endpoint()]
        prefix = len(endpoints) > 1 or any(endpoint.id != "default" for endpoint in endpoints)

        models: list[ModelInfo] = []
        errors: list[Exception] = []
        for endpoint in endpoints:
            try:
                models.extend(
                    await self._list_models_for_endpoint(endpoint, prefix=prefix)
                )
            except Exception as exc:
                errors.append(exc)
                if len(endpoints) == 1:
                    raise
                from codeflow import debug
                debug.log_error(exc, f"Unable to list models for endpoint {endpoint.id}")

        if not models and errors:
            raise errors[0]
        return models

    def _chat_payload(
        self,
        *,
        endpoint: ModelEndpointSettings,
        model: str,
        messages: list[dict],
        tools: Optional[list[dict]],
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
        }
        if stream:
            payload["stream"] = True

        stream_options_configured = False
        for key, value in self._request_params_for(endpoint).items():
            if key in {"model", "messages", "input", "stream", "tools"}:
                continue
            if stream and key == "stream_options":
                stream_options_configured = True
                if isinstance(value, dict):
                    payload["stream_options"] = dict(value)
                elif value is not None:
                    payload["stream_options"] = value
                continue
            payload[key] = value

        if stream:
            if not stream_options_configured:
                payload["stream_options"] = {"include_usage": True}
            elif isinstance(payload.get("stream_options"), dict):
                payload["stream_options"].setdefault("include_usage", True)
        if tools:
            payload["tools"] = tools
        return payload

    def _responses_payload(
        self,
        *,
        endpoint: ModelEndpointSettings,
        model: str,
        messages: list[dict],
        tools: Optional[list[dict]],
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "input": self._messages_to_responses_input(messages),
        }
        if stream:
            payload["stream"] = True
        for key, value in self._request_params_for(endpoint).items():
            if key in {
                "model",
                "messages",
                "input",
                "stream",
                "tools",
                "stream_options",
            }:
                continue
            payload[key] = value
        if tools:
            payload["tools"] = self._tools_to_responses_tools(tools)
        return payload

    def _messages_to_responses_input(self, messages: list[dict]) -> list[dict]:
        items: list[dict] = []
        for message in messages:
            role = message.get("role", "user")
            if role == "tool":
                items.append({
                    "type": "function_call_output",
                    "call_id": message.get("tool_call_id") or "",
                    "output": message.get("content") or "",
                })
                continue

            tool_calls = message.get("tool_calls") or []
            content = message.get("content")
            if content:
                items.append({"role": role, "content": content})
            if tool_calls:
                for tool_call in tool_calls:
                    function = tool_call.get("function") or {}
                    items.append({
                        "type": "function_call",
                        "call_id": tool_call.get("id") or "",
                        "name": function.get("name") or "",
                        "arguments": function.get("arguments") or "",
                    })
                continue
            if not content and role in {"system", "developer", "user", "assistant"}:
                items.append({"role": role, "content": ""})
        return items

    def _tools_to_responses_tools(self, tools: list[dict]) -> list[dict]:
        converted: list[dict] = []
        for tool in tools:
            if tool.get("type") != "function":
                converted.append(dict(tool))
                continue
            function = tool.get("function")
            if isinstance(function, dict):
                converted.append({
                    "type": "function",
                    "name": function.get("name", ""),
                    "description": function.get("description", ""),
                    "parameters": function.get("parameters", {}),
                })
            else:
                converted.append(dict(tool))
        return converted

    def _api_debug_metadata(
        self,
        *,
        endpoint: ModelEndpointSettings,
        method: str,
        url: str,
        raw_model: str,
        selected_model: str,
        messages: list[dict],
        tools: Optional[list[dict]],
        stream: bool,
        protocol: Optional[str] = None,
        estimated_input_tokens: Optional[int] = None,
    ) -> dict[str, Any]:
        return {
            "endpoint_id": endpoint.id,
            "endpoint_name": endpoint.name,
            "protocol": protocol or endpoint.protocol,
            "method": method,
            "url": url,
            "raw_model": raw_model,
            "selected_model": selected_model,
            "stream": stream,
            "message_count": len(messages),
            "tool_count": len(tools or []),
            "estimated_input_tokens": estimated_input_tokens,
            "request_params": self._request_params_for(endpoint),
        }

    @staticmethod
    def _usage_debug_data(usage: Optional[TokenUsage]) -> Optional[dict[str, int]]:
        if usage is None:
            return None
        return OpenAIClient._usage_to_debug_dict(usage)

    async def _stream_internal(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None
    ) -> AsyncIterator[StreamChunk]:
        """Internal stream method without retry logic"""
        endpoint, raw_model, selected_model = self._resolve_endpoint_and_model(model)
        if endpoint.protocol == "responses":
            async for chunk in self._responses_stream_internal(
                endpoint=endpoint,
                raw_model=raw_model,
                selected_model=selected_model,
                messages=messages,
                tools=tools,
            ):
                yield chunk
            return

        async for chunk in self._chat_stream_internal(
            endpoint=endpoint,
            raw_model=raw_model,
            selected_model=selected_model,
            messages=messages,
            tools=tools,
        ):
            yield chunk

    async def _chat_stream_internal(
        self,
        *,
        endpoint: ModelEndpointSettings,
        raw_model: str,
        selected_model: str,
        messages: list[dict],
        tools: Optional[list[dict]],
    ) -> AsyncIterator[StreamChunk]:
        payload = self._chat_payload(
            endpoint=endpoint,
            model=raw_model,
            messages=messages,
            tools=tools,
            stream=True,
        )

        input_tokens_estimate = self._estimate_request_tokens(messages, tools)
        output_tokens_estimate = 0
        reported_usage: Optional[TokenUsage] = None
        started_at = time.perf_counter()
        completed = False
        base_url = self._normalize_base_url(endpoint.base_url)
        url = f"{base_url}/v1/chat/completions"
        from codeflow import debug
        debug.log_api_request(
            self._api_debug_metadata(
                endpoint=endpoint,
                method="POST",
                url=url,
                raw_model=raw_model,
                selected_model=selected_model,
                messages=messages,
                tools=tools,
                stream=True,
                protocol="chat",
                estimated_input_tokens=input_tokens_estimate,
            )
        )
        
        async with self.client.stream(
            "POST",
            url,
            headers=self._auth_headers(endpoint.api_key),
            json=payload
        ) as resp:
            if resp.status_code >= 400:
                error_body = (await resp.aread()).decode("utf-8", errors="replace")
                debug.log_api_response({
                    "endpoint_id": endpoint.id,
                    "protocol": "chat",
                    "url": url,
                    "status_code": resp.status_code,
                    "elapsed_ms": (time.perf_counter() - started_at) * 1000,
                    "completed": False,
                    "error_body_chars": len(error_body),
                })
                # Provide context-rich error messages for auth failures
                if resp.status_code in (401, 403):
                    hint = (
                        f"Authentication failed for endpoint '{endpoint.id}' "
                        f"({endpoint.name}) at {base_url}/v1/chat/completions. "
                        f"Please verify the API key is correct and has access to the chat completions API. "
                        f"Use /auth to update the key."
                    )
                else:
                    hint = f"API error {resp.status_code} on endpoint '{endpoint.id}' at {base_url}/v1/chat/completions"
                debug.log_error(
                    httpx.HTTPStatusError(
                        f"{hint}\n{error_body}",
                        request=resp.request,
                        response=resp,
                    ),
                    hint,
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
                            if self._is_terminal_usage_chunk(chunk):
                                from codeflow import debug
                                if debug.is_debug_enabled():
                                    debug.log_model_usage(
                                        self._usage_to_debug_dict(chunk.usage)
                                    )
                        output_tokens_estimate += self._estimate_chunk_output_tokens(chunk)
                        yield chunk
            else:
                completed = True

        elapsed_ms = (time.perf_counter() - started_at) * 1000
        debug.log_api_response({
            "endpoint_id": endpoint.id,
            "protocol": "chat",
            "url": url,
            "status_code": resp.status_code,
            "elapsed_ms": elapsed_ms,
            "completed": completed,
            "estimated_input_tokens": input_tokens_estimate,
            "estimated_output_tokens": output_tokens_estimate,
            "reported_usage": self._usage_debug_data(reported_usage),
        })

        if completed:
            self._record_usage(
                model_name=selected_model,
                elapsed_ms=elapsed_ms,
                usage=reported_usage,
                fallback_input_tokens=input_tokens_estimate,
                fallback_output_tokens=output_tokens_estimate,
            )

    async def _responses_stream_internal(
        self,
        *,
        endpoint: ModelEndpointSettings,
        raw_model: str,
        selected_model: str,
        messages: list[dict],
        tools: Optional[list[dict]],
    ) -> AsyncIterator[StreamChunk]:
        payload = self._responses_payload(
            endpoint=endpoint,
            model=raw_model,
            messages=messages,
            tools=tools,
            stream=True,
        )
        input_tokens_estimate = self._estimate_request_tokens(messages, tools)
        output_tokens_estimate = 0
        reported_usage: Optional[TokenUsage] = None
        started_at = time.perf_counter()
        completed = False
        base_url = self._normalize_base_url(endpoint.base_url)
        url = f"{base_url}/v1/responses"
        response_calls: dict[str, dict[str, Any]] = {}
        item_to_call_key: dict[str, str] = {}
        output_index_to_call_key: dict[str, str] = {}
        from codeflow import debug
        debug.log_api_request(
            self._api_debug_metadata(
                endpoint=endpoint,
                method="POST",
                url=url,
                raw_model=raw_model,
                selected_model=selected_model,
                messages=messages,
                tools=tools,
                stream=True,
                protocol="responses",
                estimated_input_tokens=input_tokens_estimate,
            )
        )

        async with self.client.stream(
            "POST",
            url,
            headers=self._auth_headers(endpoint.api_key),
            json=payload,
        ) as resp:
            if resp.status_code >= 400:
                error_body = (await resp.aread()).decode("utf-8", errors="replace")
                debug.log_api_response({
                    "endpoint_id": endpoint.id,
                    "protocol": "responses",
                    "url": url,
                    "status_code": resp.status_code,
                    "elapsed_ms": (time.perf_counter() - started_at) * 1000,
                    "completed": False,
                    "error_body_chars": len(error_body),
                })
                if resp.status_code in (401, 403):
                    hint = (
                        f"Authentication failed for endpoint '{endpoint.id}' "
                        f"({endpoint.name}) at {base_url}/v1/responses. "
                        f"Please verify the API key is correct and has access. "
                        f"Use /auth to update the key."
                    )
                else:
                    hint = f"API error {resp.status_code} on endpoint '{endpoint.id}' at {base_url}/v1/responses"
                debug.log_error(
                    httpx.HTTPStatusError(
                        f"{hint}\n{error_body}",
                        request=resp.request,
                        response=resp,
                    ),
                    hint,
                )
                resp.raise_for_status()

            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str == "[DONE]":
                    completed = True
                    break
                chunks = self._parse_responses_event(
                    data_str,
                    response_calls=response_calls,
                    item_to_call_key=item_to_call_key,
                    output_index_to_call_key=output_index_to_call_key,
                )
                for chunk in chunks:
                    if chunk.usage is not None:
                        reported_usage = chunk.usage
                        if self._is_terminal_usage_chunk(chunk):
                            from codeflow import debug
                            if debug.is_debug_enabled():
                                debug.log_model_usage(
                                    self._usage_to_debug_dict(chunk.usage)
                                )
                    output_tokens_estimate += self._estimate_chunk_output_tokens(chunk)
                    yield chunk
            else:
                completed = True

        elapsed_ms = (time.perf_counter() - started_at) * 1000
        debug.log_api_response({
            "endpoint_id": endpoint.id,
            "protocol": "responses",
            "url": url,
            "status_code": resp.status_code,
            "elapsed_ms": elapsed_ms,
            "completed": completed,
            "estimated_input_tokens": input_tokens_estimate,
            "estimated_output_tokens": output_tokens_estimate,
            "reported_usage": self._usage_debug_data(reported_usage),
        })

        if completed:
            self._record_usage(
                model_name=selected_model,
                elapsed_ms=elapsed_ms,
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
        selected_model = model or self.current_model

        while attempts < self.retry_settings.max_attempts:
            try:
                async for chunk in self._stream_internal(messages, tools, model):
                    emitted[0] = True
                    yield chunk
                return
            except Exception as e:
                if emitted[0]:
                    # Stream already started yielding data — we cannot retry
                    # because partial content has been delivered upstream.
                    # For timeout exceptions, gracefully end the stream so the
                    # caller can keep whatever content was already received.
                    if isinstance(e, httpx.TimeoutException):
                        from codeflow import debug
                        debug.log_error(e, "Stream timeout after partial data received")
                        yield StreamChunk(
                            finish_reason="timeout",
                            content="\n[Stream timed out — partial response received. You can continue the conversation to pick up where it left off.]",
                        )
                        return
                    from codeflow import debug
                    debug.log_error(e, "Stream failed after partial data received")
                    raise
                if not _should_retry(e, self.retry_settings):
                    from codeflow import debug
                    debug.log_error(e, "Model stream failed without retry")
                    raise
                last_exception = e
                attempts += 1
                if attempts < self.retry_settings.max_attempts:
                    retry_after = _extract_retry_after_from_exception(e)
                    if retry_after is not None:
                        wait_time = min(retry_after, self.retry_settings.max_wait)
                    else:
                        wait_time = _calculate_backoff(attempts, self.retry_settings)

                    from codeflow import debug
                    debug.log_retry(
                        error=e,
                        attempt=attempts,
                        max_attempts=self.retry_settings.max_attempts,
                        wait_seconds=wait_time,
                        retry_after=retry_after,
                    )

                    if wait_time > 30.0:
                        await asyncio.sleep(wait_time / 2)
                        await self._cache_ping(selected_model)
                        await asyncio.sleep(wait_time / 2)
                    else:
                        await asyncio.sleep(wait_time)

        if last_exception:
            from codeflow import debug
            debug.log_error(last_exception, "Model stream failed after retry attempts exhausted")
            raise last_exception

    async def _cache_ping(self, model: str) -> None:
        from codeflow.agent.prompt_builder import DEFAULT_SYSTEM_PROMPT
        messages = [{"role": "system", "content": DEFAULT_SYSTEM_PROMPT}]
        try:
            await asyncio.wait_for(
                self._send_keepalive(messages, model),
                timeout=15.0,
            )
        except (asyncio.TimeoutError, Exception):
            pass

    async def _send_keepalive(self, messages: list[dict], model: str, tools=None) -> None:
        endpoint, raw_model, _ = self._resolve_endpoint_and_model(model)
        base_url = self._normalize_base_url(endpoint.base_url)
        payload = {
            "model": raw_model,
            "messages": messages,
            "max_tokens": 1,
            "temperature": 0,
        }
        # Include tools in the keepalive payload so the prefix-cache sees
        # the same token sequence as the real request.  Most providers
        # incorporate tool definitions in the cached prefix.
        if tools:
            payload["tools"] = tools
        if endpoint.protocol == "responses":
            url = f"{base_url}/v1/responses"
        else:
            url = f"{base_url}/v1/chat/completions"

        headers = self._auth_headers(endpoint.api_key)
        from codeflow.config.ssl_config import get_httpx_verify
        from codeflow import debug
        started_at = time.perf_counter()
        debug.log_api_request({
            "endpoint_id": endpoint.id,
            "endpoint_name": endpoint.name,
            "protocol": endpoint.protocol,
            "method": "POST",
            "url": url,
            "raw_model": raw_model,
            "selected_model": model,
            "stream": False,
            "kind": "cache_keepalive",
            "message_count": len(messages),
            "tool_count": len(tools or []),
        })
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), verify=get_httpx_verify()) as cli:
            resp = await cli.post(url, json=payload, headers=headers)
            debug.log_api_response({
                "endpoint_id": endpoint.id,
                "protocol": endpoint.protocol,
                "url": url,
                "status_code": resp.status_code,
                "elapsed_ms": (time.perf_counter() - started_at) * 1000,
                "completed": resp.status_code < 400,
                "kind": "cache_keepalive",
            })
            resp.raise_for_status()

    async def _warm_cache(self, messages: list[dict], model: str, tools=None) -> bool:
        """Send a warmup request to rebuild prefix cache after context changes.

        Uses the provided messages (prefix + first few turns) with max_tokens=1.
        When ``tools`` is provided, it is included in the warmup payload so
        that the tool-definition portion of the prefix is also warmed.
        Returns True on success, False on failure (warmup failures are non-fatal).
        """
        from codeflow import debug
        try:
            await asyncio.wait_for(
                self._send_keepalive(messages, model, tools=tools),
                timeout=10.0,
            )
            debug.log("Cache warmup succeeded")
            return True
        except (asyncio.TimeoutError, Exception) as exc:
            debug.log_error(exc, "Cache warmup failed")
            return False

    def _parse_chunk(self, data_str: str) -> Optional[StreamChunk]:
        """Parse SSE chunk into StreamChunk"""
        try:
            data = self._loads_sse_json(data_str)
            raw_usage = data.get("usage")
            usage = self._parse_usage(raw_usage)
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

    def _parse_responses_event(
        self,
        data_str: str,
        *,
        response_calls: dict[str, dict[str, Any]],
        item_to_call_key: dict[str, str],
        output_index_to_call_key: dict[str, str],
    ) -> list[StreamChunk]:
        try:
            data = self._loads_sse_json(data_str)
        except json.JSONDecodeError:
            if data_str:
                from codeflow import debug
                debug.log_error(ValueError(data_str), "Dropped malformed Responses SSE event")
            return []

        event_type = data.get("type")
        if event_type == "response.output_text.delta":
            return [StreamChunk(content=str(data.get("delta") or ""))]

        if event_type in {
            "response.reasoning_text.delta",
            "response.reasoning_summary_text.delta",
        }:
            return [StreamChunk(reasoning_content=str(data.get("delta") or ""))]

        if event_type == "response.output_item.added":
            item = data.get("item") or {}
            if item.get("type") != "function_call":
                return []
            output_index = self._int_value(data.get("output_index", item.get("output_index", 0)))
            item_id = str(item.get("id") or "")
            call_id = str(item.get("call_id") or item_id or f"call_{output_index}")
            call_key = call_id or item_id or str(output_index)
            if item_id:
                item_to_call_key[item_id] = call_key
            output_index_to_call_key[str(output_index)] = call_key
            response_calls[call_key] = {
                "id": call_id,
                "index": output_index,
                "name": item.get("name"),
                "arguments": item.get("arguments") or "",
            }
            tool_call = {
                "id": call_id,
                "index": output_index,
                "name": item.get("name"),
                "arguments": item.get("arguments") or "",
            }
            return [
                StreamChunk(
                    tool_call=tool_call,
                    tool_calls=[tool_call],
                    finish_reason="tool_calls",
                )
            ]

        if event_type == "response.function_call_arguments.delta":
            output_index = self._int_value(data.get("output_index", 0))
            item_id = str(data.get("item_id") or "")
            call_key = (
                item_to_call_key.get(item_id)
                or output_index_to_call_key.get(str(output_index))
                or item_id
                or str(output_index)
            )
            call = response_calls.setdefault(
                call_key,
                {
                    "id": call_key,
                    "index": output_index,
                    "name": None,
                    "arguments": "",
                },
            )
            delta = str(data.get("delta") or "")
            call["arguments"] = str(call.get("arguments") or "") + delta
            tool_call = {
                "id": call.get("id"),
                "index": call.get("index", output_index),
                "name": call.get("name"),
                "arguments": delta,
            }
            return [
                StreamChunk(
                    tool_call=tool_call,
                    tool_calls=[tool_call],
                    finish_reason="tool_calls",
                )
            ]

        if event_type == "response.function_call_arguments.done":
            output_index = self._int_value(data.get("output_index", 0))
            item_id = str(data.get("item_id") or "")
            call_id = str(data.get("call_id") or "")
            name = data.get("name")
            call_key = (
                item_to_call_key.get(item_id)
                or output_index_to_call_key.get(str(output_index))
                or call_id
                or item_id
                or str(output_index)
            )
            call = response_calls.setdefault(
                call_key,
                {
                    "id": call_id or call_key,
                    "index": output_index,
                    "name": name,
                    "arguments": "",
                },
            )
            if call_id:
                call["id"] = call_id
            if name:
                call["name"] = name
            existing_arguments = str(call.get("arguments") or "")
            if existing_arguments:
                return []
            arguments = str(data.get("arguments") or "")
            call["arguments"] = arguments
            tool_call = {
                "id": call.get("id"),
                "index": call.get("index", output_index),
                "name": call.get("name"),
                "arguments": arguments,
            }
            return [
                StreamChunk(
                    tool_call=tool_call,
                    tool_calls=[tool_call],
                    finish_reason="tool_calls",
                )
            ]

        if event_type == "response.output_item.done":
            item = data.get("item") or {}
            if item.get("type") != "function_call":
                return []
            output_index = self._int_value(data.get("output_index", item.get("output_index", 0)))
            item_id = str(item.get("id") or "")
            call_id = str(item.get("call_id") or item_id or f"call_{output_index}")
            call_key = (
                item_to_call_key.get(item_id)
                or output_index_to_call_key.get(str(output_index))
                or call_id
            )
            existing = response_calls.get(call_key)
            arguments = str(item.get("arguments") or "")
            existing_arguments = str((existing or {}).get("arguments") or "")
            if existing_arguments:
                return []
            if existing is not None:
                existing["arguments"] = arguments
            tool_call = {
                "id": call_id,
                "index": output_index,
                "name": item.get("name"),
                "arguments": arguments,
            }
            return [
                StreamChunk(
                    tool_call=tool_call,
                    tool_calls=[tool_call],
                    finish_reason="tool_calls",
                )
            ]

        if event_type == "response.completed":
            response = data.get("response") or {}
            return [
                StreamChunk(
                    finish_reason="stop",
                    usage=self._parse_usage(response.get("usage")),
                )
            ]

        return []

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
    def _is_terminal_usage_chunk(chunk: StreamChunk) -> bool:
        return bool(
            chunk.usage is not None
            and not chunk.content
            and not chunk.reasoning_content
            and not chunk.tool_call
            and not chunk.tool_calls
        )

    @staticmethod
    def _usage_to_debug_dict(usage: TokenUsage) -> dict[str, int]:
        data = {
            "prompt_tokens": usage.input_tokens,
            "completion_tokens": usage.output_tokens,
            "total_tokens": usage.input_tokens + usage.output_tokens,
        }
        if usage.cached_input_tokens:
            data["cached_tokens"] = usage.cached_input_tokens
        return data

    @staticmethod
    def _loads_sse_json(data_str: str) -> Any:
        """Load one SSE JSON payload, tolerating a trailing comment line."""
        decoder = json.JSONDecoder()
        data, end = decoder.raw_decode(data_str)
        trailing = data_str[end:].strip()
        if trailing and not trailing.startswith(":"):
            raise json.JSONDecodeError("Extra data", data_str, end)
        return data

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
        return len(self.encoder.encode(json.dumps(payload, ensure_ascii=False)))

    def _estimate_text_tokens(self, text: str) -> int:
        if not text:
            return 0
        return len(self.encoder.encode(text))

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
        endpoint, raw_model, selected_model = self._resolve_endpoint_and_model(model)
        if endpoint.protocol == "responses":
            return await self._responses_complete(
                endpoint=endpoint,
                raw_model=raw_model,
                selected_model=selected_model,
                messages=messages,
                tools=tools,
            )
        return await self._chat_complete(
            endpoint=endpoint,
            raw_model=raw_model,
            selected_model=selected_model,
            messages=messages,
            tools=tools,
        )

    async def _chat_complete(
        self,
        *,
        endpoint: ModelEndpointSettings,
        raw_model: str,
        selected_model: str,
        messages: list[dict],
        tools: Optional[list[dict]],
    ) -> str:
        payload = self._chat_payload(
            endpoint=endpoint,
            model=raw_model,
            messages=messages,
            tools=tools,
            stream=False,
        )
        input_tokens_estimate = self._estimate_request_tokens(messages, tools)
        started_at = time.perf_counter()
        base_url = self._normalize_base_url(endpoint.base_url)
        url = f"{base_url}/v1/chat/completions"
        from codeflow import debug
        debug.log_api_request(
            self._api_debug_metadata(
                endpoint=endpoint,
                method="POST",
                url=url,
                raw_model=raw_model,
                selected_model=selected_model,
                messages=messages,
                tools=tools,
                stream=False,
                protocol="chat",
                estimated_input_tokens=input_tokens_estimate,
            )
        )
        resp = await self.client.post(
            url,
            headers=self._auth_headers(endpoint.api_key),
            json=payload
        )
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        if resp.status_code >= 400:
            debug.log_api_response({
                "endpoint_id": endpoint.id,
                "protocol": "chat",
                "url": url,
                "status_code": resp.status_code,
                "elapsed_ms": elapsed_ms,
                "completed": False,
                "estimated_input_tokens": input_tokens_estimate,
            })
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or [{}]
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        usage = self._parse_usage(data.get("usage"))
        output_tokens_estimate = self._estimate_text_tokens(content)
        debug.log_api_response({
            "endpoint_id": endpoint.id,
            "protocol": "chat",
            "url": url,
            "status_code": resp.status_code,
            "elapsed_ms": elapsed_ms,
            "completed": True,
            "estimated_input_tokens": input_tokens_estimate,
            "estimated_output_tokens": output_tokens_estimate,
            "reported_usage": self._usage_debug_data(usage),
        })
        self._record_usage(
            model_name=selected_model,
            elapsed_ms=elapsed_ms,
            usage=usage,
            fallback_input_tokens=input_tokens_estimate,
            fallback_output_tokens=output_tokens_estimate,
        )
        return content

    async def _responses_complete(
        self,
        *,
        endpoint: ModelEndpointSettings,
        raw_model: str,
        selected_model: str,
        messages: list[dict],
        tools: Optional[list[dict]],
    ) -> str:
        payload = self._responses_payload(
            endpoint=endpoint,
            model=raw_model,
            messages=messages,
            tools=tools,
            stream=False,
        )
        input_tokens_estimate = self._estimate_request_tokens(messages, tools)
        started_at = time.perf_counter()
        base_url = self._normalize_base_url(endpoint.base_url)
        url = f"{base_url}/v1/responses"
        from codeflow import debug
        debug.log_api_request(
            self._api_debug_metadata(
                endpoint=endpoint,
                method="POST",
                url=url,
                raw_model=raw_model,
                selected_model=selected_model,
                messages=messages,
                tools=tools,
                stream=False,
                protocol="responses",
                estimated_input_tokens=input_tokens_estimate,
            )
        )
        resp = await self.client.post(
            url,
            headers=self._auth_headers(endpoint.api_key),
            json=payload,
        )
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        if resp.status_code >= 400:
            debug.log_api_response({
                "endpoint_id": endpoint.id,
                "protocol": "responses",
                "url": url,
                "status_code": resp.status_code,
                "elapsed_ms": elapsed_ms,
                "completed": False,
                "estimated_input_tokens": input_tokens_estimate,
            })
        resp.raise_for_status()
        data = resp.json()
        content = self._extract_responses_output_text(data)
        usage = self._parse_usage(data.get("usage"))
        output_tokens_estimate = self._estimate_text_tokens(content)
        debug.log_api_response({
            "endpoint_id": endpoint.id,
            "protocol": "responses",
            "url": url,
            "status_code": resp.status_code,
            "elapsed_ms": elapsed_ms,
            "completed": True,
            "estimated_input_tokens": input_tokens_estimate,
            "estimated_output_tokens": output_tokens_estimate,
            "reported_usage": self._usage_debug_data(usage),
        })
        self._record_usage(
            model_name=selected_model,
            elapsed_ms=elapsed_ms,
            usage=usage,
            fallback_input_tokens=input_tokens_estimate,
            fallback_output_tokens=output_tokens_estimate,
        )
        return content

    def _extract_responses_output_text(self, data: dict[str, Any]) -> str:
        output_text = data.get("output_text")
        if isinstance(output_text, str):
            return output_text

        parts: list[str] = []
        for item in data.get("output") or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "message":
                for content_item in item.get("content") or []:
                    if not isinstance(content_item, dict):
                        continue
                    text = content_item.get("text")
                    if isinstance(text, str):
                        parts.append(text)
            elif item.get("type") in {"output_text", "message"}:
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)


def _parse_retry_after(response: httpx.Response) -> Optional[float]:
    """Parse Retry-After header from a 429 response.

    Returns seconds to wait, or None if header is absent/malformed.
    """
    header = response.headers.get("Retry-After")
    if not header:
        return None
    header = header.strip()
    if not header:
        return None
    try:
        seconds = int(header)
        return float(seconds)
    except ValueError:
        pass
    from email.utils import parsedate_to_datetime
    try:
        retry_date = parsedate_to_datetime(header)
        delay = retry_date.timestamp() - time.time()
        return max(0.0, delay)
    except Exception:
        return None


def _extract_retry_after_from_exception(exception: Exception) -> Optional[float]:
    """Extract Retry-After delay from an HTTPStatusError if it has a response."""
    if isinstance(exception, httpx.HTTPStatusError):
        try:
            return _parse_retry_after(exception.response)
        except Exception:
            return None
    return None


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
