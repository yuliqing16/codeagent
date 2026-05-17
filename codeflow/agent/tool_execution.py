"""Shared helpers for tool-call aggregation and argument parsing."""

from __future__ import annotations

import json
from typing import Optional


def aggregate_tool_call_chunks(tool_call_chunks: list[dict]) -> list[dict[str, str]]:
    aggregated: dict[int, dict[str, str]] = {}
    for tool_call in tool_call_chunks:
        index = tool_call.get("index", 0)
        current = aggregated.setdefault(index, {"id": "", "name": "", "arguments": ""})
        if tool_call.get("id"):
            current["id"] = tool_call["id"]
        if tool_call.get("name"):
            current["name"] = tool_call["name"]
        if tool_call.get("arguments"):
            current["arguments"] += tool_call.get("arguments", "")

    return [
        aggregated[index]
        for index in sorted(aggregated)
        if aggregated[index].get("id") and aggregated[index].get("name")
    ]


def parse_tool_arguments(name: str, args_str: Optional[str]) -> tuple[Optional[dict], Optional[str]]:
    try:
        result = json.loads(args_str) if args_str else {}
        if not isinstance(result, dict):
            return None, f"Error: Tool arguments must be a JSON object, got {type(result).__name__}"
        return result, None
    except json.JSONDecodeError:
        return None, f"Error: Invalid JSON arguments for {name}: {args_str}"
