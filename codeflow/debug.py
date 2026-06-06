"""Debug logging module for tracing prompts, responses, and tool calls"""

import json
import os
import platform
import re
import sys
import traceback
from datetime import datetime
from typing import Any, Optional


class DebugLogger:
    """Debug logger that writes to debug.txt in working directory"""
    
    _instance: Optional["DebugLogger"] = None
    _enabled: bool = False
    _file_path: str = ""
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    @classmethod
    def enable(cls, work_dir: str = ".") -> None:
        """Enable debug logging"""
        cls._enabled = True
        cls._file_path = os.path.join(work_dir, "debug.txt")
        # Clear previous log
        with open(cls._file_path, "w", encoding="utf-8") as f:
            f.write(f"=== Debug Log Started at {datetime.now().isoformat()} ===\n\n")
            f.write("Environment:\n")
            f.write(f"  cwd: {os.getcwd()}\n")
            f.write(f"  work_dir: {os.path.abspath(work_dir)}\n")
            f.write(f"  python: {sys.version.split()[0]}\n")
            f.write(f"  platform: {platform.platform()}\n")
            f.write(f"  argv: {cls._sanitize_content(' '.join(sys.argv))}\n\n")
    
    @classmethod
    def disable(cls) -> None:
        """Disable debug logging"""
        cls._enabled = False
    
    @classmethod
    def is_enabled(cls) -> bool:
        """Check if debug logging is enabled"""
        return cls._enabled
    
    @classmethod
    def _sanitize_content(cls, content: str) -> str:
        if not isinstance(content, str):
            content = str(content)
        content = re.sub(r'sk-[a-zA-Z0-9]{20,}', '[REDACTED]', content)
        content = re.sub(r'Bearer\s+[a-zA-Z0-9._-]{20,}', 'Bearer [REDACTED]', content)
        content = re.sub(
            r'((?:api[_-]?key|access[_-]?token)["\']?\s*[:=]\s*["\']?)[^"\'\s,}]{8,}',
            r'\1[REDACTED]',
            content,
            flags=re.IGNORECASE,
        )
        content = re.sub(r'(api[_-]?key["\s:=]+)[a-zA-Z0-9._-]{8,}', r'\1[REDACTED]', content)
        return content

    @classmethod
    def _sanitize_json(cls, value: Any) -> str:
        try:
            text = json.dumps(value, ensure_ascii=False, indent=2, default=str)
        except TypeError:
            text = str(value)
        return cls._sanitize_content(text)

    @staticmethod
    def _timestamp() -> str:
        return datetime.now().strftime("%H:%M:%S.%f")[:-3]

    @staticmethod
    def _truncate(content: str, limit: int) -> tuple[str, int]:
        if len(content) <= limit:
            return content, 0
        return content[:limit], len(content) - limit

    @staticmethod
    def _message_content(msg: dict) -> str:
        content = msg.get("content") or ""
        if isinstance(content, str):
            return content
        try:
            return json.dumps(content, ensure_ascii=False, default=str)
        except TypeError:
            return str(content)

    @classmethod
    def _write(cls, content: str) -> None:
        if not cls._enabled or not cls._file_path:
            return
        with open(cls._file_path, "a", encoding="utf-8") as f:
            f.write(content)
    
    @classmethod
    def log_separator(cls) -> None:
        """Write a separator line"""
        cls._write("\n" + "=" * 80 + "\n\n")
    
    @classmethod
    def log_user_input(cls, prompt: str) -> None:
        """Log user input prompt"""
        if not cls._enabled:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        cls._write(f"[{timestamp}] 📥 USER INPUT:\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"{cls._sanitize_content(prompt)}\n")
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_model_request(
        cls,
        messages: list[dict],
        model: str,
        tools: Optional[list] = None,
        metadata: Optional[dict[str, Any]] = None,
        token_estimate: Optional[int] = None,
    ) -> None:
        """Log model request details"""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        cls._write(f"[{timestamp}] 🤖 MODEL REQUEST (model: {model}):\n")
        cls._write("-" * 40 + "\n")
        if metadata:
            cls._write("Metadata:\n")
            cls._write(f"{cls._sanitize_json(metadata)}\n")
        if token_estimate is not None:
            cls._write(f"Estimated request tokens: {token_estimate}\n")
        cls._write(f"Messages ({len(messages)}):\n")
        for i, msg in enumerate(messages):
            role = msg.get("role", "unknown")
            content = cls._sanitize_content(cls._message_content(msg))
            tool_calls = msg.get("tool_calls") or []
            prefix = f" [{i}] {role.upper()} ({len(content)} chars"
            if tool_calls:
                prefix += f", {len(tool_calls)} tool_calls"
            prefix += "): "
            if role == "system":
                cls._write(f"{prefix}{content[:200]}{'...' if len(content) > 200 else ''}\n")
            elif role == "user":
                cls._write(f"{prefix}{content[:500]}{'...' if len(content) > 500 else ''}\n")
            elif role == "assistant":
                if content:
                    cls._write(f"{prefix}{content[:500]}{'...' if len(content) > 500 else ''}\n")
                else:
                    cls._write(f"{prefix}(tool calls only)\n")
            elif role == "tool":
                cls._write(f"{prefix}(id: {msg.get('tool_call_id', '')}) {content[:200]}{'...' if len(content) > 200 else ''}\n")
            else:
                cls._write(f"{prefix}{str(content)[:100]}\n")
        
        if tools:
            cls._write(f"\nTools available ({len(tools)}): {[t.get('function', {}).get('name', 'unknown') for t in tools]}\n")
        
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_model_response(
        cls,
        content: str,
        reasoning: str = "",
        finish_reason: Optional[str] = None,
        tool_calls: Optional[list[dict]] = None,
        elapsed_ms: Optional[float] = None,
    ) -> None:
        """Log model response"""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        cls._write(f"[{timestamp}] 📤 MODEL RESPONSE:\n")
        cls._write("-" * 40 + "\n")
        if finish_reason:
            cls._write(f"Finish reason: {finish_reason}\n")
        if elapsed_ms is not None:
            cls._write(f"Elapsed: {elapsed_ms:.2f}ms\n")
        cls._write(f"Content chars: {len(content or '')}\n")
        cls._write(f"Reasoning chars: {len(reasoning or '')}\n")
        
        if reasoning:
            cls._write(f"[REASONING]:\n{cls._sanitize_content(reasoning)}\n\n")
        
        if tool_calls:
            cls._write(f"Tool calls ({len(tool_calls)}):\n")
            for call in tool_calls:
                arguments = call.get("arguments") or ""
                cls._write(
                    " - "
                    f"id={call.get('id', '')} "
                    f"name={call.get('name', '')} "
                    f"arguments_chars={len(arguments)}\n"
                )
            cls._write("\n")

        sanitized_content = cls._sanitize_content(content or "")
        cls._write(f"{sanitized_content}\n")
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_tool_call(cls, name: str, args: dict, call_id: str = "") -> None:
        """Log tool call start"""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        cls._write(f"[{timestamp}] 🔧 TOOL CALL: {name} (id: {call_id})\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"Arguments:\n{cls._sanitize_json(args)}\n")
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_tool_result(cls, name: str, result: str, elapsed_ms: float, call_id: str = "") -> None:
        """Log tool call result"""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        result = cls._sanitize_content(result or "")
        visible_result, omitted_chars = cls._truncate(result, 2000)
        cls._write(f"[{timestamp}] ✅ TOOL RESULT: {name} (id: {call_id})\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"Time: {elapsed_ms:.2f}ms\n")
        cls._write(f"Result chars: {len(result)}\n")
        cls._write(f"Result:\n{visible_result}")
        if omitted_chars:
            cls._write(f"\n[truncated {omitted_chars} chars]\n")
        else:
            cls._write("\n")
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_error(cls, error: Exception, message: str = "") -> None:
        """Log an error with full traceback"""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        cls._write(f"[{timestamp}] ❌ ERROR: {cls._sanitize_content(message)}\n")
        cls._write(f"Exception: {type(error).__name__}: {cls._sanitize_content(str(error))}\n")
        cls._write(f"Traceback:\n{cls._sanitize_content(traceback.format_exc())}\n")
        cls._write("-" * 40 + "\n\n")

    @classmethod
    def log_model_usage(cls, usage: dict) -> None:
        """Log model usage information from API response"""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        cls._write(f"[{timestamp}] 📊 MODEL USAGE:\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"{cls._sanitize_json(usage)}\n")
        cls._write("-" * 40 + "\n\n")

    @classmethod
    def log_api_request(cls, metadata: dict[str, Any]) -> None:
        """Log outbound API request metadata without sensitive headers."""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        cls._write(f"[{timestamp}] 🌐 API REQUEST:\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"{cls._sanitize_json(metadata)}\n")
        cls._write("-" * 40 + "\n\n")

    @classmethod
    def log_api_response(cls, metadata: dict[str, Any]) -> None:
        """Log inbound API response metadata and timing."""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        cls._write(f"[{timestamp}] 🌐 API RESPONSE:\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"{cls._sanitize_json(metadata)}\n")
        cls._write("-" * 40 + "\n\n")

    @classmethod
    def log_retry(
        cls,
        *,
        error: Exception,
        attempt: int,
        max_attempts: int,
        wait_seconds: Optional[float],
        retry_after: Optional[float],
    ) -> None:
        """Log retry decisions for model API requests."""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        metadata = {
            "attempt": attempt,
            "max_attempts": max_attempts,
            "wait_seconds": wait_seconds,
            "retry_after": retry_after,
            "exception_type": type(error).__name__,
            "exception": str(error),
        }
        cls._write(f"[{timestamp}] 🔁 RETRY:\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"{cls._sanitize_json(metadata)}\n")
        cls._write("-" * 40 + "\n\n")

    @classmethod
    def log_info(cls, message: str) -> None:
        """Log a general info message (useful for cache diagnostics)."""
        if not cls._enabled:
            return
        timestamp = cls._timestamp()
        cls._write(f"[{timestamp}] ℹ️  {cls._sanitize_content(message)}\n")


# Convenience functions
def enable_debug(work_dir: str = ".") -> None:
    """Enable debug logging"""
    DebugLogger.enable(work_dir)


def disable_debug() -> None:
    """Disable debug logging"""
    DebugLogger.disable()


def is_debug_enabled() -> bool:
    """Check if debug logging is enabled"""
    return DebugLogger.is_enabled()


def log_user_input(prompt: str) -> None:
    """Log user input"""
    DebugLogger.log_user_input(prompt)


def log_model_request(
    messages: list[dict],
    model: str,
    tools: Optional[list] = None,
    metadata: Optional[dict[str, Any]] = None,
    token_estimate: Optional[int] = None,
) -> None:
    """Log model request"""
    DebugLogger.log_model_request(messages, model, tools, metadata, token_estimate)


def log_model_response(
    content: str,
    reasoning: str = "",
    finish_reason: Optional[str] = None,
    tool_calls: Optional[list[dict]] = None,
    elapsed_ms: Optional[float] = None,
) -> None:
    """Log model response"""
    DebugLogger.log_model_response(content, reasoning, finish_reason, tool_calls, elapsed_ms)


def log_tool_call(name: str, args: dict, call_id: str = "") -> None:
    """Log tool call"""
    DebugLogger.log_tool_call(name, args, call_id)


def log_tool_result(name: str, result: str, elapsed_ms: float, call_id: str = "") -> None:
    """Log tool result"""
    DebugLogger.log_tool_result(name, result, elapsed_ms, call_id)


def log_error(error: Exception, message: str = "") -> None:
    """Log error"""
    DebugLogger.log_error(error, message)


def log_model_usage(usage: dict) -> None:
    """Log model usage information"""
    DebugLogger.log_model_usage(usage)


def log_api_request(metadata: dict[str, Any]) -> None:
    """Log outbound API request metadata"""
    DebugLogger.log_api_request(metadata)


def log_api_response(metadata: dict[str, Any]) -> None:
    """Log inbound API response metadata"""
    DebugLogger.log_api_response(metadata)


def log_retry(
    *,
    error: Exception,
    attempt: int,
    max_attempts: int,
    wait_seconds: Optional[float],
    retry_after: Optional[float],
) -> None:
    """Log retry decisions"""
    DebugLogger.log_retry(
        error=error,
        attempt=attempt,
        max_attempts=max_attempts,
        wait_seconds=wait_seconds,
        retry_after=retry_after,
    )


def log_separator() -> None:
    """Log separator"""
    DebugLogger.log_separator()


def log(message: str) -> None:
    """Log a general info message"""
    DebugLogger.log_info(message)
