import pytest
from codeflow.model.client import OpenAIClient, ModelInfo, StreamChunk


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
