"""OpenAI-compatible API client"""

import json
from dataclasses import dataclass
from typing import AsyncIterator, Optional
import httpx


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
    finish_reason: Optional[str] = None


class OpenAIClient:
    """OpenAI-compatible API client"""
    
    def __init__(self, base_url: str, api_key: str):
        self.base_url = self._normalize_base_url(base_url)
        self.api_key = api_key
        self.current_model: str = ""
        self._client: Optional[httpx.AsyncClient] = None
    
    def _normalize_base_url(self, url: str) -> str:
        """Normalize base URL - remove trailing /v1 if present"""
        url = url.rstrip("/")
        if url.endswith("/v1"):
            url = url[:-3]
        return url
    
    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=120.0)
        return self._client
    
    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None
    
    async def list_models(self) -> list[ModelInfo]:
        """Fetch available models from API"""
        resp = await self.client.get(
            f"{self.base_url}/v1/models",
            headers={"Authorization": f"Bearer {self.api_key}"}
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            ModelInfo(id=m["id"], owned_by=m.get("owned_by", "unknown"))
            for m in data.get("data", [])
        ]
    
    async def stream(
        self,
        messages: list[dict],
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None
    ) -> AsyncIterator[StreamChunk]:
        """Stream chat completion"""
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
    
    def _parse_chunk(self, data_str: str) -> Optional[StreamChunk]:
        """Parse SSE chunk into StreamChunk"""
        try:
            data = json.loads(data_str)
            delta = data.get("choices", [{}])[0].get("delta", {})
            # Handle null values from API: use or "" instead of .get default
            # because .get(key, default) returns None when key exists but value is null
            content = delta.get("content") or ""
            reasoning_content = delta.get("reasoning_content") or ""
            tool_calls = delta.get("tool_calls")
            finish_reason = data.get("choices", [{}])[0].get("finish_reason")
            
            tool_call = None
            if tool_calls:
                tc = tool_calls[0]
                tool_call = {
                    "id": tc.get("id"),
                    "name": tc.get("function", {}).get("name"),
                    "arguments": tc.get("function", {}).get("arguments", "")
                }
            
            return StreamChunk(
                content=content,
                reasoning_content=reasoning_content,
                tool_call=tool_call,
                finish_reason=finish_reason
            )
        except (json.JSONDecodeError, KeyError, IndexError):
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
        
        payload = {
            "model": model,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools
        
        resp = await self.client.post(
            f"{self.base_url}/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
