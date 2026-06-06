"""Model-facing tool schemas for subagent operations."""

SUBAGENT_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "spawn_agent",
            "description": (
                "Launch a subagent for a CLEARLY INDEPENDENT task that can run in parallel.\n\n"
                "While the subagent runs in the background, do meaningful non-overlapping work immediately.\n"
                "Use this when tasks are truly independent (no shared state, no sequential dependency).\n\n"
                "Available agent types:\n"
                "- explore: Codebase search and exploration (read-only)\n"
                "- plan: Architecture and implementation planning (read-only)\n"
                "- general-purpose: General coding tools; writes/process tools require allow_writes=true\n"
                "- Custom agents defined in .codeflow/agents/*.toml"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "The task description for the subagent",
                    },
                    "description": {
                        "type": "string",
                        "description": "Optional short label for the subagent task.",
                    },
                    "agent_type": {
                        "type": "string",
                        "description": "Agent type. Defaults to 'general-purpose'. Available: explore, plan, general-purpose, plus custom agents from .codeflow/agents/*.toml.",
                    },
                    "subagent_type": {
                        "type": "string",
                        "description": "Alias for agent_type.",
                    },
                    "model": {
                        "type": "string",
                        "description": "Optional model override for this subagent",
                    },
                    "fork_turns": {
                        "type": "integer",
                        "description": "Parent conversation turns to fork (null=isolated, 0=all). Default: isolated.",
                    },
                    "allow_writes": {
                        "type": "boolean",
                        "description": "Allow file-mutating or process-running tools. Defaults to false.",
                    },
                },
                "required": ["message"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wait_agents",
            "description": "Wait for subagents to complete and retrieve their results. Prefer longer timeouts (minutes) to avoid busy polling.",
            "parameters": {
                "type": "object",
                "properties": {
                    "targets": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of subagent task IDs to wait for. If omitted or empty, waits for all active or completed subagents.",
                    },
                    "timeout": {
                        "type": "number",
                        "description": "Maximum wait time in seconds. Defaults to the configured SubAgent timeout.",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_message",
            "description": "Send a message to a running subagent without triggering a new turn. Delivered when it finishes its current turn.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "The subagent task ID",
                    },
                    "content": {
                        "type": "string",
                        "description": "The message content",
                    },
                },
                "required": ["target", "content"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "followup_task",
            "description": "Send a message to a subagent AND trigger it to start a new turn immediately.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "The subagent task ID",
                    },
                    "content": {
                        "type": "string",
                        "description": "The follow-up task content",
                    },
                },
                "required": ["target", "content"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_agent",
            "description": "Close a subagent and all its child subagents. Free up resources when work is no longer needed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "The subagent task ID to close",
                    },
                },
                "required": ["target"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_agents",
            "description": "List all currently alive subagents with their status and task IDs.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
]
