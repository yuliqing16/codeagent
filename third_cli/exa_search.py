#!/usr/bin/env python3
"""Standalone Exa MCP web search CLI.

Usage:
    python3 third_cli/exa_search.py "Match法案是什么"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Sequence


EXA_MCP_URL = "https://mcp.exa.ai/mcp"


def parse_mcp_response(body: str) -> str:
    """Extract the first text content item from MCP JSON or SSE responses."""

    def parse_payload(payload: str) -> str:
        payload = payload.strip()
        if not payload.startswith("{"):
            return ""
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return ""

        result = data.get("result")
        if not isinstance(result, dict):
            return ""
        content = result.get("content")
        if not isinstance(content, list):
            return ""

        for item in content:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if isinstance(text, str) and text.strip():
                return text
        return ""

    direct = parse_payload(body)
    if direct:
        return direct

    for line in body.splitlines():
        if not line.startswith("data: "):
            continue
        parsed = parse_payload(line[6:])
        if parsed:
            return parsed
    return ""


def search_exa(
    query: str,
    *,
    num_results: int = 8,
    context_max_characters: int = 20000,
    livecrawl: str = "fallback",
    search_type: str = "auto",
    api_key: str | None = None,
) -> str:
    """Call Exa's hosted MCP web_search_exa tool."""
    url = EXA_MCP_URL
    if api_key:
        url = f"{url}?exaApiKey={urllib.parse.quote(api_key)}"

    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "web_search_exa",
            "arguments": {
                "query": query,
                "type": search_type,
                "numResults": num_results,
                "livecrawl": livecrawl,
                "contextMaxCharacters": context_max_characters,
            },
        },
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "User-Agent": "third-cli-exa-search/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Exa MCP returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to connect to Exa MCP: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("Exa MCP request timed out") from exc

    result = parse_mcp_response(body)
    if not result:
        raise RuntimeError("Exa MCP returned no searchable text")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Search the web through Exa's hosted MCP endpoint.",
    )
    parser.add_argument("query", help="Search query")
    parser.add_argument(
        "-n",
        "--num-results",
        type=int,
        default=8,
        help="Number of search results to request, default: 8",
    )
    parser.add_argument(
        "--context-max-characters",
        type=int,
        default=20000,
        help="Maximum characters of search context to request, default: 20000",
    )
    parser.add_argument(
        "--livecrawl",
        choices=("fallback", "preferred"),
        default="fallback",
        help="Live crawl mode, default: fallback",
    )
    parser.add_argument(
        "--type",
        choices=("auto", "fast", "deep"),
        default="auto",
        help="Search type, default: auto",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("EXA_API_KEY"),
        help="Optional Exa API key. Defaults to EXA_API_KEY.",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    search_func: Callable[..., str] = search_exa,
) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = search_func(
            args.query,
            num_results=args.num_results,
            context_max_characters=args.context_max_characters,
            livecrawl=args.livecrawl,
            search_type=args.type,
            api_key=args.api_key,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
