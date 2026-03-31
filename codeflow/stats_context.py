"""Shared stats-data collection for TUI and REPL."""

from __future__ import annotations


def collect_stats_data(app) -> dict:
    context = app.agent.context
    settings = app.settings

    total_tokens = context.count_rendered_tokens()
    max_tokens = settings.get_max_context_tokens()
    usage_percent = (total_tokens / max_tokens * 100) if max_tokens > 0 else 0

    basic = {
        "total_tokens": total_tokens,
        "max_tokens": max_tokens,
        "usage_percent": usage_percent,
        "model": app.agent.model_client.current_model,
        "needs_compress": context.should_compress(),
        "needs_warn": context.should_warn_compression(),
    }

    layers = {
        "system": {
            "tokens": context.system_layer.count_tokens(),
            "items": 1,
            "description": "System prompt",
        },
        "project_docs": {
            "tokens": context.project_docs_layer.count_tokens(),
            "items": len(context.project_docs_layer.docs),
            "description": "Project docs",
        },
        "project": {
            "tokens": context.project_layer.count_tokens(),
            "items": len(context.project_layer.files),
            "description": "File context",
        },
        "conversation": {
            "tokens": context.conversation_layer.count_tokens(),
            "items": len(context.conversation_layer.messages),
            "description": "Messages",
        },
    }

    budget = {
        "system_priority": True,
        "project_percent": 30,
        "conversation_percent": 70,
    }

    files = []
    for path, file_ctx in context.project_layer.files.items():
        file_tokens = len(context.system_layer._encoder.encode(file_ctx.to_context_string()))
        files.append({"path": path, "tokens": file_tokens})

    messages = {"user": 0, "assistant": 0, "tool": 0, "total": 0}
    for msg in context.conversation_layer.messages:
        messages[msg.role] = messages.get(msg.role, 0) + 1
        messages["total"] += 1

    return {
        "basic": basic,
        "layers": layers,
        "budget": budget,
        "files": files,
        "messages": messages,
    }
