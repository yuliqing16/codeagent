import pytest
import json
import httpx
from unittest.mock import AsyncMock, patch, MagicMock
from codeflow.model.client import OpenAIClient, ModelInfo, StreamChunk
from codeflow.config.settings import ModelEndpointSettings, RetrySettings


@pytest.mark.asyncio
async def test_list_models(httpx_mock):
    httpx_mock.add_response(
        method="GET",
        url="https://api.test.com/v1/models",
        json={
            "data": [
                {"id": "gpt-4o", "owned_by": "openai"},
                {"id": "gpt-4o-mini", "owned_by": "openai"},
            ]
        }
    )
    
    client = OpenAIClient(base_url="https://api.test.com", api_key="test-key")
    models = await client.list_models()
    
    assert len(models) == 2
    assert models[0].id == "gpt-4o"
    assert models[1].id == "gpt-4o-mini"
    await client.close()


@pytest.mark.asyncio
async def test_list_models_aggregates_enabled_endpoints(httpx_mock):
    httpx_mock.add_response(
        method="GET",
        url="https://api.openai.test/v1/models",
        json={"data": [{"id": "gpt-4o", "owned_by": "openai"}]},
    )
    httpx_mock.add_response(
        method="GET",
        url="https://api.local.test/v1/models",
        json={"data": [{"id": "llama3", "owned_by": "local"}]},
    )

    client = OpenAIClient(
        base_url="https://unused.test/v1",
        api_key="unused",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                name="OpenAI",
                base_url="https://api.openai.test/v1",
                api_key="openai-key",
                enabled=True,
            ),
            ModelEndpointSettings(
                id="local",
                name="Local",
                base_url="https://api.local.test/v1",
                api_key="local-key",
                enabled=True,
            ),
            ModelEndpointSettings(
                id="disabled",
                name="Disabled",
                base_url="https://disabled.test/v1",
                api_key="disabled-key",
                enabled=False,
            ),
        ],
        current_endpoint="openai",
    )

    models = await client.list_models()

    assert [model.id for model in models] == ["openai/gpt-4o", "local/llama3"]
    assert models[0].raw_id == "gpt-4o"
    assert models[0].endpoint_id == "openai"
    assert models[1].endpoint_name == "Local"
    await client.close()


@pytest.mark.asyncio
async def test_current_model_reference_ignores_disabled_endpoint_when_enabled_exists(httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.local.test/v1/chat/completions",
        json={"choices": [{"message": {"content": "local response"}}]},
    )

    client = OpenAIClient(
        base_url="https://unused.test/v1",
        api_key="unused",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                name="OpenAI",
                base_url="https://api.openai.test/v1",
                api_key="openai-key",
                default_model="gpt-4o",
                enabled=False,
            ),
            ModelEndpointSettings(
                id="local",
                name="Local",
                base_url="https://api.local.test/v1",
                api_key="local-key",
                default_model="llama3",
                enabled=True,
            ),
        ],
        current_endpoint="openai",
    )
    client.current_model = "openai/gpt-4o"

    result = await client.complete(messages=[{"role": "user", "content": "Hi"}])

    assert result == "local response"
    sent = httpx_mock.get_requests()[0]
    body = json.loads(sent.read())
    assert str(sent.url) == "https://api.local.test/v1/chat/completions"
    assert body["model"] == "llama3"
    assert sent.headers["authorization"] == "Bearer local-key"
    await client.close()


@pytest.mark.asyncio
async def test_model_info():
    info = ModelInfo(id="test-model", owned_by="test")
    assert info.id == "test-model"


@pytest.mark.asyncio
async def test_complete(httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.test.com/v1/chat/completions",
        json={
            "choices": [
                {"message": {"content": "Hello, world!"}}
            ]
        }
    )
    
    client = OpenAIClient(base_url="https://api.test.com", api_key="test-key")
    client.current_model = "gpt-4o"
    
    result = await client.complete(messages=[{"role": "user", "content": "Hi"}])
    assert result == "Hello, world!"
    await client.close()


@pytest.mark.asyncio
async def test_responses_complete_uses_responses_endpoint(httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.test.com/v1/responses",
        json={
            "output_text": "Hello from responses",
            "usage": {"input_tokens": 3, "output_tokens": 4},
        },
    )

    client = OpenAIClient(
        base_url="https://api.test.com/v1",
        api_key="test-key",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                base_url="https://api.test.com/v1",
                api_key="test-key",
                protocol="responses",
            )
        ],
        current_endpoint="openai",
    )
    client.current_model = "openai/gpt-5"

    result = await client.complete(messages=[{"role": "user", "content": "Hi"}])

    assert result == "Hello from responses"
    sent = httpx_mock.get_requests()[0]
    body = json.loads(sent.read())
    assert body["model"] == "gpt-5"
    assert body["input"] == [{"role": "user", "content": "Hi"}]
    assert "messages" not in body
    await client.close()


@pytest.mark.asyncio
async def test_responses_stream_parses_text_and_function_call_events(httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.test.com/v1/responses",
        text="\n\n".join([
            'data: {"type":"response.output_text.delta","delta":"Hi"}',
            (
                'data: {"type":"response.output_item.added","output_index":0,'
                '"item":{"id":"fc_1","type":"function_call","call_id":"call_1",'
                '"name":"Read","arguments":""}}'
            ),
            (
                'data: {"type":"response.function_call_arguments.delta",'
                '"output_index":0,"item_id":"fc_1","delta":"{\\"file_path\\""}'
            ),
            (
                'data: {"type":"response.function_call_arguments.delta",'
                '"output_index":0,"item_id":"fc_1","delta":": \\"demo.py\\"}"}'
            ),
            (
                'data: {"type":"response.completed","response":{"usage":'
                '{"input_tokens":12,"output_tokens":7}}}'
            ),
            "data: [DONE]",
        ]),
        headers={"content-type": "text/event-stream"},
    )

    client = OpenAIClient(
        base_url="https://api.test.com/v1",
        api_key="test-key",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                base_url="https://api.test.com/v1",
                api_key="test-key",
                protocol="responses",
            )
        ],
        current_endpoint="openai",
    )
    client.current_model = "openai/gpt-5"

    chunks = [
        chunk
        async for chunk in client.stream(
            messages=[{"role": "user", "content": "Hi"}],
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "Read",
                        "description": "Read a file",
                        "parameters": {"type": "object"},
                    },
                }
            ],
        )
    ]

    assert chunks[0].content == "Hi"
    tool_fragments = [chunk.tool_call for chunk in chunks if chunk.tool_call]
    assert tool_fragments[0]["id"] == "call_1"
    assert tool_fragments[0]["name"] == "Read"
    assert "".join(fragment["arguments"] for fragment in tool_fragments) == '{"file_path": "demo.py"}'
    assert any(chunk.usage and chunk.usage.input_tokens == 12 for chunk in chunks)
    sent = httpx_mock.get_requests()[0]
    body = json.loads(sent.read())
    assert body["model"] == "gpt-5"
    assert body["tools"] == [
        {
            "type": "function",
            "name": "Read",
            "description": "Read a file",
            "parameters": {"type": "object"},
        }
    ]
    await client.close()


@pytest.mark.asyncio
async def test_responses_stream_uses_done_event_function_arguments(httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.test.com/v1/responses",
        text="\n\n".join([
            (
                'data: {"type":"response.output_item.added","output_index":0,'
                '"item":{"id":"fc_1","type":"function_call","call_id":"call_1",'
                '"name":"Read","arguments":""}}'
            ),
            (
                'data: {"type":"response.output_item.done","output_index":0,'
                '"item":{"id":"fc_1","type":"function_call","call_id":"call_1",'
                '"name":"Read","arguments":"{\\"file_path\\": \\"demo.py\\"}"}}'
            ),
            (
                'data: {"type":"response.completed","response":{"usage":'
                '{"input_tokens":12,"output_tokens":7}}}'
            ),
            "data: [DONE]",
        ]),
        headers={"content-type": "text/event-stream"},
    )

    client = OpenAIClient(
        base_url="https://api.test.com/v1",
        api_key="test-key",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                base_url="https://api.test.com/v1",
                api_key="test-key",
                protocol="responses",
            )
        ],
        current_endpoint="openai",
    )
    client.current_model = "openai/gpt-5"

    chunks = [
        chunk
        async for chunk in client.stream(
            messages=[{"role": "user", "content": "Hi"}],
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "Read",
                        "description": "Read a file",
                        "parameters": {"type": "object"},
                    },
                }
            ],
        )
    ]

    tool_fragments = [chunk.tool_call for chunk in chunks if chunk.tool_call]
    assert tool_fragments[-1]["id"] == "call_1"
    assert tool_fragments[-1]["name"] == "Read"
    assert "".join(fragment["arguments"] for fragment in tool_fragments) == '{"file_path": "demo.py"}'
    await client.close()


@pytest.mark.asyncio
async def test_responses_stream_uses_function_arguments_done_event(httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.test.com/v1/responses",
        text="\n\n".join([
            (
                'data: {"type":"response.output_item.added","output_index":0,'
                '"item":{"id":"fc_1","type":"function_call","call_id":"call_1",'
                '"name":"Read","arguments":""}}'
            ),
            (
                'data: {"type":"response.function_call_arguments.done",'
                '"output_index":0,"item_id":"fc_1","arguments":"{\\"file_path\\": \\"demo.py\\"}"}'
            ),
            "data: [DONE]",
        ]),
        headers={"content-type": "text/event-stream"},
    )

    client = OpenAIClient(
        base_url="https://api.test.com/v1",
        api_key="test-key",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                base_url="https://api.test.com/v1",
                api_key="test-key",
                protocol="responses",
            )
        ],
        current_endpoint="openai",
    )
    client.current_model = "openai/gpt-5"

    chunks = [
        chunk
        async for chunk in client.stream(
            messages=[{"role": "user", "content": "Hi"}],
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "Read",
                        "description": "Read a file",
                        "parameters": {"type": "object"},
                    },
                }
            ],
        )
    ]

    tool_fragments = [chunk.tool_call for chunk in chunks if chunk.tool_call]
    assert "".join(fragment["arguments"] for fragment in tool_fragments) == '{"file_path": "demo.py"}'
    await client.close()


@pytest.mark.asyncio
async def test_responses_stream_accepts_arguments_done_without_added_event(httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="https://api.test.com/v1/responses",
        text="\n\n".join([
            (
                'data: {"type":"response.function_call_arguments.done",'
                '"output_index":0,"item_id":"fc_1","call_id":"call_1",'
                '"name":"Read","arguments":"{\\"file_path\\": \\"demo.py\\"}"}'
            ),
            "data: [DONE]",
        ]),
        headers={"content-type": "text/event-stream"},
    )

    client = OpenAIClient(
        base_url="https://api.test.com/v1",
        api_key="test-key",
        endpoints=[
            ModelEndpointSettings(
                id="openai",
                base_url="https://api.test.com/v1",
                api_key="test-key",
                protocol="responses",
            )
        ],
        current_endpoint="openai",
    )
    client.current_model = "openai/gpt-5"

    chunks = [
        chunk
        async for chunk in client.stream(
            messages=[{"role": "user", "content": "Hi"}],
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "Read",
                        "description": "Read a file",
                        "parameters": {"type": "object"},
                    },
                }
            ],
        )
    ]

    tool_fragments = [chunk.tool_call for chunk in chunks if chunk.tool_call]
    assert tool_fragments == [
        {
            "id": "call_1",
            "index": 0,
            "name": "Read",
            "arguments": '{"file_path": "demo.py"}',
        }
    ]
    await client.close()


@pytest.mark.asyncio
async def test_complete_no_model():
    client = OpenAIClient(base_url="https://api.test.com", api_key="test-key")
    
    with pytest.raises(ValueError, match="No model selected"):
        await client.complete(messages=[{"role": "user", "content": "Hi"}])


@pytest.mark.asyncio
async def test_stream_no_model():
    client = OpenAIClient(base_url="https://api.test.com", api_key="test-key")
    
    with pytest.raises(ValueError, match="No model selected"):
        async for _ in client.stream(messages=[{"role": "user", "content": "Hi"}]):
            pass


def test_stream_chunk():
    chunk = StreamChunk(content="test", tool_call=None, finish_reason="stop")
    assert chunk.content == "test"
    assert chunk.finish_reason == "stop"


class TestParseChunk:
    """Tests for _parse_chunk method - this is where real API quirks happen"""
    
    def test_parse_normal_content(self):
        """Normal case: content is a string"""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{"delta": {"content": "Hello"}}]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.content == "Hello"
    
    def test_parse_null_content(self):
        """Edge case: content is null (common with some APIs like stepfun)
        
        This is the bug we fixed: delta.get("content", "") returns None
        when the key exists but value is null, not the default "".
        """
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{"delta": {"content": None}, "finish_reason": None}]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.content == ""  # Should be empty string, not None
        assert chunk.finish_reason is None
    
    def test_parse_missing_content_key(self):
        """Edge case: content key doesn't exist"""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{"delta": {}}]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.content == ""
    
    def test_parse_reasoning_content_null(self):
        """Edge case: reasoning_content is null"""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{"delta": {"reasoning_content": None}}]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.reasoning_content == ""
    
    def test_parse_finish_reason(self):
        """Normal case: finish_reason is present"""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{"delta": {}, "finish_reason": "stop"}]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.finish_reason == "stop"
    
    def test_parse_tool_call(self):
        """Normal case: tool call chunk"""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{
                "delta": {
                    "tool_calls": [{
                        "id": "call_123",
                        "function": {"name": "test_tool", "arguments": "{\"a\": 1}"}
                    }]
                }
            }]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.tool_call is not None
        assert chunk.tool_call["id"] == "call_123"
        assert chunk.tool_call["name"] == "test_tool"
        assert chunk.tool_calls is not None
        assert chunk.tool_calls[0]["index"] == 0

    def test_parse_multiple_tool_calls(self):
        """Tool call chunks should preserve all tool call fragments."""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{
                "delta": {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "function": {"name": "read", "arguments": "{\"path\": \"a\"}"},
                        },
                        {
                            "index": 1,
                            "id": "call_2",
                            "function": {"name": "write", "arguments": "{\"path\": \"b\"}"},
                        },
                    ]
                }
            }]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.tool_calls is not None
        assert len(chunk.tool_calls) == 2
        assert chunk.tool_calls[1]["name"] == "write"
    
    def test_parse_invalid_json(self):
        """Edge case: invalid JSON"""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        chunk = client._parse_chunk("not valid json")
        assert chunk is None
    
    def test_parse_empty_choices(self):
        """Edge case: empty choices array
        
        With the fix for null choices, empty array is treated the same:
        we use or [{}] fallback, so we get an empty StreamChunk.
        """
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({"choices": []})
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.content == ""
    
    def test_parse_null_choices(self):
        """Edge case: choices is null (causes NoneType subscript error)
        
        This is the bug we fixed: data.get("choices", [{}]) returns None
        when the key exists but value is null, causing NoneType[0] error.
        """
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({"choices": None})
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.content == ""
    
    def test_parse_null_delta(self):
        """Edge case: delta is null"""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({"choices": [{"delta": None}]})
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.content == ""
    
    def test_parse_null_function_in_tool_call(self):
        """Edge case: function is null in tool_calls
        
        When the API returns tool_calls with a null function object,
        we should handle it gracefully instead of NoneType.get() error.
        """
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{
                "delta": {
                    "tool_calls": [{
                        "id": "call_123",
                        "function": None
                    }]
                }
            }]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.tool_call is not None
        assert chunk.tool_call["id"] == "call_123"
        assert chunk.tool_call["name"] is None
        assert chunk.tool_call["arguments"] == ""
    
    def test_parse_missing_function_in_tool_call(self):
        """Edge case: function key missing in tool_calls"""
        client = OpenAIClient(base_url="https://test.com", api_key="test")
        data = json.dumps({
            "choices": [{
                "delta": {
                    "tool_calls": [{
                        "id": "call_123"
                    }]
                }
            }]
        })
        chunk = client._parse_chunk(data)
        assert chunk is not None
        assert chunk.tool_call is not None
        assert chunk.tool_call["id"] == "call_123"
        assert chunk.tool_call["name"] is None
        assert chunk.tool_call["arguments"] == ""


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
            yield StreamChunk(content='success', reasoning_content='', tool_call=None, finish_reason=None)
        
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
            if False:  # Make it an async generator
                yield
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
            if False:  # Make it an async generator
                yield
            raise httpx.TimeoutException("timeout")
        
        client._stream_internal = mock_stream
        
        with pytest.raises(httpx.TimeoutException):
            async for _ in client.stream([]):
                pass
        
        assert call_count == 1  # No retry
        await client.close()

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
            yield StreamChunk(content='success', reasoning_content='', tool_call=None, finish_reason=None)
        
        client._stream_internal = mock_stream
        
        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)
        
        assert call_count == 2
        await client.close()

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
            yield StreamChunk(content='success', reasoning_content='', tool_call=None, finish_reason=None)
        
        client._stream_internal = mock_stream
        
        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)
        
        assert call_count == 2
        await client.close()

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
            yield StreamChunk(content='success', reasoning_content='', tool_call=None, finish_reason=None)
        
        client._stream_internal = mock_stream
        
        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)
        
        assert call_count == 2
        await client.close()

    @pytest.mark.asyncio
    async def test_mid_stream_failure_triggers_retry(self):
        """Mid-stream failure after an emitted chunk should not retry."""
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=3, initial_wait=0.1, jitter=0)
        
        call_count = 0
        
        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            from codeflow.model.client import StreamChunk
            yield StreamChunk(content='partial', reasoning_content='', tool_call=None, finish_reason=None)
            raise httpx.ReadError("connection lost", request=MagicMock())

        client._stream_internal = mock_stream

        chunks = []
        with pytest.raises(httpx.ReadError):
            async for chunk in client.stream([]):
                chunks.append(chunk)

        assert call_count == 1
        assert len(chunks) == 1
        assert chunks[0].content == 'partial'
        await client.close()

    @pytest.mark.asyncio
    async def test_pre_first_chunk_failure_still_retries(self):
        """Retry should remain active until the first chunk is emitted."""
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=3, initial_wait=0.1, jitter=0)

        call_count = 0

        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise httpx.ReadTimeout("stalled before first token", request=MagicMock())
            yield StreamChunk(content="success", reasoning_content="", tool_call=None, finish_reason=None)

        client._stream_internal = mock_stream

        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)

        assert call_count == 2
        assert [chunk.content for chunk in chunks] == ["success"]
        await client.close()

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


class TestRemoteProtocolErrorRetry:
    @pytest.mark.asyncio
    async def test_remote_protocol_error_triggers_retry(self):
        client = OpenAIClient("https://api.test.com", "test-key")
        client.retry_settings = RetrySettings(max_attempts=3, initial_wait=0.05, jitter=0)

        call_count = 0

        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise httpx.RemoteProtocolError("server hung up", request=MagicMock())
            yield StreamChunk(content="ok", finish_reason=None)

        client._stream_internal = mock_stream

        chunks = []
        async for chunk in client.stream([]):
            chunks.append(chunk)

        assert call_count == 2
        assert [c.content for c in chunks] == ["ok"]
        await client.close()


class TestRequestParametersAndUserAgent:
    @pytest.mark.asyncio
    async def test_stream_requests_usage_and_records_cached_prompt_tokens(self, httpx_mock):
        records = []
        httpx_mock.add_response(
            method="POST",
            url="https://api.test.com/v1/chat/completions",
            text="\n\n".join([
                'data: {"choices":[{"delta":{"content":"Hi"},"finish_reason":null}]}',
                (
                    'data: {"choices":[],"usage":{"prompt_tokens":123,'
                    '"completion_tokens":45,"total_tokens":168,'
                    '"prompt_tokens_details":{"cached_tokens":100}}}'
                ),
                "data: [DONE]",
            ]),
            headers={"content-type": "text/event-stream"},
        )

        def record_usage(model_name, elapsed_ms, input_tokens, output_tokens, cached_input_tokens):
            records.append({
                "model_name": model_name,
                "elapsed_ms": elapsed_ms,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cached_input_tokens": cached_input_tokens,
            })

        client = OpenAIClient(
            base_url="https://api.test.com",
            api_key="test-key",
            usage_recorder=record_usage,
        )
        client.current_model = "gpt-4o"

        chunks = [
            chunk
            async for chunk in client.stream(messages=[{"role": "user", "content": "hi"}])
        ]

        assert [chunk.content for chunk in chunks if chunk.content] == ["Hi"]
        assert any(chunk.usage is not None for chunk in chunks)
        sent = httpx_mock.get_requests()[0]
        body = json.loads(sent.read())
        assert body["stream_options"] == {"include_usage": True}
        assert records
        assert records[0]["model_name"] == "gpt-4o"
        assert records[0]["input_tokens"] == 123
        assert records[0]["output_tokens"] == 45
        assert records[0]["cached_input_tokens"] == 100
        await client.close()

    @pytest.mark.asyncio
    async def test_complete_includes_user_agent_and_request_params(self, httpx_mock):
        """Client should send a CodeFlow User-Agent and forward configured request params."""
        from codeflow.model.client import OpenAIClient

        httpx_mock.add_response(
            method="POST",
            url="https://api.test.com/v1/chat/completions",
            json={"choices": [{"message": {"content": "ok"}}]},
        )

        client = OpenAIClient(
            base_url="https://api.test.com",
            api_key="test-key",
            request_params={"temperature": 0, "top_p": 1, "max_tokens": 256},
        )
        client.current_model = "gpt-4o"

        await client.complete(messages=[{"role": "user", "content": "hi"}])

        sent = httpx_mock.get_requests()[0]
        body = json.loads(sent.read())
        assert body["temperature"] == 0
        assert body["top_p"] == 1
        assert body["max_tokens"] == 256
        # User-Agent should mention CodeFlow
        ua = sent.headers.get("user-agent", "")
        assert "codeflow" in ua.lower()
        await client.close()


def test_parse_chunk_invalid_json_does_not_explode():
    """Malformed SSE payload returns None and does not crash."""
    client = OpenAIClient(base_url="https://test.com", api_key="test")
    assert client._parse_chunk("{not json") is None
