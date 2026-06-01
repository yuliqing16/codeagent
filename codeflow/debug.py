"""Debug logging module for tracing prompts, responses, and tool calls"""

import os
import json
import re
import traceback
from datetime import datetime
from typing import Optional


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
        content = re.sub(r'sk-[a-zA-Z0-9]{20,}', '[REDACTED]', content)
        content = re.sub(r'Bearer\s+[a-zA-Z0-9._-]{20,}', 'Bearer [REDACTED]', content)
        content = re.sub(r'(api[_-]?key["\s:=]+)[a-zA-Z0-9._-]{8,}', r'\1[REDACTED]', content)
        return content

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
        cls._write(f"{prompt}\n")
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_model_request(cls, messages: list[dict], model: str, tools: Optional[list] = None) -> None:
        """Log model request details"""
        if not cls._enabled:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        cls._write(f"[{timestamp}] 🤖 MODEL REQUEST (model: {model}):\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"Messages ({len(messages)}):\n")
        for i, msg in enumerate(messages):
            role = msg.get("role", "unknown")
            content = cls._sanitize_content(msg.get("content") or "")
            if role == "system":
                cls._write(f" [{i}] SYSTEM: {content[:200]}{'...' if len(content) > 200 else ''}\n")
            elif role == "user":
                cls._write(f" [{i}] USER: {content[:500]}{'...' if len(content) > 500 else ''}\n")
            elif role == "assistant":
                if content:
                    cls._write(f" [{i}] ASSISTANT: {content[:500]}{'...' if len(content) > 500 else ''}\n")
                else:
                    cls._write(f" [{i}] ASSISTANT: (tool calls only)\n")
            elif role == "tool":
                cls._write(f" [{i}] TOOL ({msg.get('tool_call_id', '')}): {content[:200]}{'...' if len(content) > 200 else ''}\n")
            else:
                cls._write(f" [{i}] {role.upper()}: {str(content)[:100]}\n")
        
        if tools:
            cls._write(f"\nTools available: {[t.get('function', {}).get('name', 'unknown') for t in tools]}\n")
        
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_model_response(cls, content: str, reasoning: str = "") -> None:
        """Log model response"""
        if not cls._enabled:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        cls._write(f"[{timestamp}] 📤 MODEL RESPONSE:\n")
        cls._write("-" * 40 + "\n")
        
        if reasoning:
            cls._write(f"[REASONING]:\n{reasoning}\n\n")
        
        cls._write(f"{content}\n")
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_tool_call(cls, name: str, args: dict, call_id: str = "") -> None:
        """Log tool call start"""
        if not cls._enabled:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        cls._write(f"[{timestamp}] 🔧 TOOL CALL: {name} (id: {call_id})\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"Arguments:\n{cls._sanitize_content(json.dumps(args, ensure_ascii=False, indent=2))}\n")
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_tool_result(cls, name: str, result: str, elapsed_ms: float, call_id: str = "") -> None:
        """Log tool call result"""
        if not cls._enabled:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        cls._write(f"[{timestamp}] ✅ TOOL RESULT: {name} (id: {call_id})\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"Time: {elapsed_ms:.2f}ms\n")
        cls._write(f"Result:\n{result[:2000]}{'...' if len(result) > 2000 else ''}\n")
        cls._write("-" * 40 + "\n\n")
    
    @classmethod
    def log_error(cls, error: Exception, message: str = "") -> None:
        """Log an error with full traceback"""
        if not cls._enabled:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        cls._write(f"[{timestamp}] ❌ ERROR: {message}\n")
        cls._write(f"Exception: {type(error).__name__}: {str(error)}\n")
        cls._write(f"Traceback:\n{traceback.format_exc()}\n")
        cls._write("-" * 40 + "\n\n")

    @classmethod
    def log_model_usage(cls, usage: dict) -> None:
        """Log model usage information from API response"""
        if not cls._enabled:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        cls._write(f"[{timestamp}] 📊 MODEL USAGE:\n")
        cls._write("-" * 40 + "\n")
        cls._write(f"{json.dumps(usage, ensure_ascii=False, indent=2)}\n")
        cls._write("-" * 40 + "\n\n")

    @classmethod
    def log_info(cls, message: str) -> None:
        """Log a general info message (useful for cache diagnostics)."""
        if not cls._enabled:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        cls._write(f"[{timestamp}] ℹ️  {message}\n")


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


def log_model_request(messages: list[dict], model: str, tools: Optional[list] = None) -> None:
    """Log model request"""
    DebugLogger.log_model_request(messages, model, tools)


def log_model_response(content: str, reasoning: str = "") -> None:
    """Log model response"""
    DebugLogger.log_model_response(content, reasoning)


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


def log_separator() -> None:
    """Log separator"""
    DebugLogger.log_separator()


def log(message: str) -> None:
    """Log a general info message"""
    DebugLogger.log_info(message)
