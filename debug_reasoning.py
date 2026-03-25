#!/usr/bin/env python3
"""Debug script to check if reasoning content is returned from API"""

import asyncio
import json
import httpx


async def test_stream():
    """Test streaming API to see raw response"""
    
    # Get settings from environment or use defaults
    import os
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.moonshot.cn")
    api_key = os.environ.get("OPENAI_API_KEY", "")
    model = os.environ.get("MODEL", "kimi-k2.5")
    
    if not api_key:
        print("Error: OPENAI_API_KEY not set")
        return
    
    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "What is 2+2? Please show your reasoning."}
    ]
    
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
    }
    
    print(f"Testing API: {base_url}")
    print(f"Model: {model}")
    print(f"Messages: {json.dumps(messages, indent=2)}")
    print("-" * 50)
    
    async with httpx.AsyncClient() as client:
        async with client.stream(
            "POST",
            f"{base_url}/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=60.0
        ) as resp:
            resp.raise_for_status()
            
            reasoning_parts = []
            content_parts = []
            
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    
                    try:
                        data = json.loads(data_str)
                        choices = data.get("choices", [{}])
                        delta = choices[0].get("delta", {})
                        
                        content = delta.get("content")
                        reasoning = delta.get("reasoning_content")
                        
                        if content:
                            content_parts.append(content)
                            print(f"[CONTENT] {content!r}")
                        
                        if reasoning:
                            reasoning_parts.append(reasoning)
                            print(f"[REASONING] {reasoning!r}")
                        
                        # Print raw delta for debugging
                        if not content and not reasoning:
                            print(f"[RAW DELTA] {delta}")
                            
                    except json.JSONDecodeError as e:
                        print(f"[PARSE ERROR] {e}: {data_str}")
    
    print("-" * 50)
    print(f"Total reasoning content: {''.join(reasoning_parts)!r}")
    print(f"Total content: {''.join(content_parts)!r}")


if __name__ == "__main__":
    asyncio.run(test_stream())
