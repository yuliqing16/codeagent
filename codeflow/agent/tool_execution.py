"""Shared helpers for tool-call aggregation and argument parsing."""

from __future__ import annotations

import json
import asyncio
import time
from typing import Awaitable, Callable, Optional

from codeflow.tools.registry import ToolRegistry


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


async def run_tool(
    *,
    tool_call: dict,
    tool_registry: ToolRegistry,
    allowed_tools: Optional[set[str]] = None,
    on_tool_start: Optional[Callable[[str, dict, str], None]] = None,
    on_tool_end: Optional[Callable[[str, str, float, str], None]] = None,
    on_tool_call: Optional[Callable[[str, dict], None]] = None,
    default_timeout_ms: Optional[int] = None,
) -> str:
    """Execute a single tool call with consistent error handling and callbacks.

    Used by both the top-level Agent and SubAgent so behavior stays in sync.
    """
    from codeflow import debug

    name = tool_call.get("name") or ""
    args_str = tool_call.get("arguments", "{}")
    call_id = tool_call.get("id") or f"{name}-{time.time()}"

    if allowed_tools is not None and name not in allowed_tools:
        return f"Error: Tool '{name}' is not allowed for this request"

    args, parse_error = parse_tool_arguments(name, args_str)
    if parse_error:
        debug.log_error(ValueError(parse_error), f"Failed to parse tool arguments for {name}")
        return parse_error
    if not isinstance(args, dict):
        return f"Error: Tool arguments must be a JSON object, got {type(args).__name__}"

    tool = tool_registry.get(name)
    if not tool:
        return f"Error: Unknown tool: {name}"

    debug.log_tool_call(name, args, call_id)

    if on_tool_start:
        try:
            on_tool_start(name, args, call_id)
        except Exception as exc:
            debug.log_error(exc, f"Error in on_tool_start callback for {name}")
    if on_tool_call:
        try:
            on_tool_call(name, args)
        except Exception as exc:
            debug.log_error(exc, f"Error in on_tool_call callback for {name}")

    # Yield control to the event loop so that UI updates triggered by
    # on_tool_start (e.g. mounting a ToolCallWidget, updating the status
    # bar) have a chance to render before the potentially synchronous
    # tool.execute() runs.  Without this, tools whose execute() method
    # never awaits (like WriteTool) complete within the same event-loop
    # iteration, and the "running" state is never painted.
    await asyncio.sleep(0)

    start_time = time.perf_counter()
    try:
        timeout_ms = (
            getattr(tool, "default_timeout_ms", None)
            if getattr(tool, "default_timeout_ms", None) is not None
            else default_timeout_ms
        )
        if timeout_ms is not None and timeout_ms > 0:
            result = await asyncio.wait_for(
                tool.execute(**args),
                timeout=timeout_ms / 1000,
            )
        else:
            result = await tool.execute(**args)
        if result is None:
            result = ""
    except asyncio.TimeoutError:
        timeout_ms = (
            getattr(tool, "default_timeout_ms", None)
            if getattr(tool, "default_timeout_ms", None) is not None
            else default_timeout_ms
        )
        result = f"Error: Tool '{name}' timed out after {int(timeout_ms or 0)}ms"
    except Exception as exc:
        debug.log_error(exc, f"Error executing tool {name}")
        result = f"Error: {type(exc).__name__}: {exc}"
    elapsed_ms = (time.perf_counter() - start_time) * 1000

    debug.log_tool_result(name, result, elapsed_ms, call_id)

    if on_tool_end:
        try:
            on_tool_end(name, result, elapsed_ms, call_id)
        except Exception as exc:
            debug.log_error(exc, f"Error in on_tool_end callback for {name}")

    return result


async def run_tool_batch(
    *,
    tool_calls: list[dict],
    tool_registry: ToolRegistry,
    execute_tool: Callable[[dict], Awaitable[str]],
) -> list[str]:
    """Execute a model tool-call batch with shared concurrency policy.

    Calls are parallel only when the target tool accepts the parsed arguments as
    parallel-safe. Everything else is flushed and executed in model order.
    """
    results: list[str] = [""] * len(tool_calls)
    parallel_group: list[tuple[int, dict]] = []

    async def flush_parallel_group() -> None:
        nonlocal parallel_group
        if not parallel_group:
            return
        group = parallel_group
        parallel_group = []
        group_results = await asyncio.gather(
            *(execute_tool(tc) for _, tc in group)
        )
        for (index, _), result in zip(group, group_results):
            results[index] = result

    for index, tc in enumerate(tool_calls):
        name = tc.get("name") or ""
        tool = tool_registry.get(name)
        args, parse_error = parse_tool_arguments(name, tc.get("arguments"))
        is_parallel_safe = bool(
            tool
            and parse_error is None
            and tool.is_parallel_safe(args)
        )
        if is_parallel_safe:
            parallel_group.append((index, tc))
            continue

        await flush_parallel_group()
        results[index] = await execute_tool(tc)

    await flush_parallel_group()
    return results
