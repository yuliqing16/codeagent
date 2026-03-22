"""Context management for conversation history and files"""

from dataclasses import dataclass, field
from typing import Optional, Any
import tiktoken


@dataclass
class ToolCall:
    """A tool call in an assistant message"""
    id: str
    type: str = "function"
    name: str = ""
    arguments: str = ""


@dataclass
class Message:
    """A single message in the conversation"""
    role: str
    content: Optional[str] = None
    tool_calls: Optional[list[ToolCall]] = None
    tool_call_id: Optional[str] = None  # For tool role messages


@dataclass
class FileContext:
    """Context for a loaded file"""
    path: str
    content: str
    last_modified: float = 0.0
    
    def to_context_string(self) -> str:
        return f"--- {self.path} ---\n{self.content}\n--- end ---"


class ContextManager:
    """Manages conversation context and loaded files"""
    
    SYSTEM_PROMPT = """You are CodeFlow, an AI coding assistant. You help users with software development tasks including:
- Reading, writing, and editing code
- Executing shell commands
- Answering questions about codebases
- Debugging and fixing issues

Always use the appropriate tools to accomplish tasks. Be concise and helpful."""
    
    def __init__(self, max_tokens: int = 100000):
        self.messages: list[Message] = []
        self.files: dict[str, FileContext] = {}
        self.max_tokens = max_tokens
        self._encoder = tiktoken.get_encoding("cl100k_base")
    
    def add_message(
        self,
        role: str,
        content: Optional[str] = None,
        tool_calls: Optional[list[ToolCall]] = None,
        tool_call_id: Optional[str] = None
    ):
        """Add a message to the conversation"""
        self.messages.append(Message(
            role=role,
            content=content,
            tool_calls=tool_calls,
            tool_call_id=tool_call_id
        ))
    
    def add_file(self, path: str, content: str, last_modified: float = 0.0):
        """Add a file to the context"""
        import time
        self.files[path] = FileContext(
            path=path,
            content=content,
            last_modified=last_modified or time.time()
        )
    
    def remove_file(self, path: str):
        """Remove a file from context"""
        self.files.pop(path, None)
    
    def clear(self):
        """Clear all messages and files"""
        self.messages.clear()
        self.files.clear()
    
    def count_tokens(self) -> int:
        """Count total tokens in context"""
        total = 0
        
        # Count system prompt
        total += len(self._encoder.encode(self.SYSTEM_PROMPT))
        
        # Count messages
        for msg in self.messages:
            total += len(self._encoder.encode(msg.role))
            if msg.content:
                total += len(self._encoder.encode(msg.content))
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    total += len(self._encoder.encode(tc.name))
                    total += len(self._encoder.encode(tc.arguments))
        
        # Count files
        for file_ctx in self.files.values():
            total += len(self._encoder.encode(file_ctx.to_context_string()))
        
        return total
    
    def build_messages(self) -> list[dict]:
        """Build messages list for API call"""
        result = [{"role": "system", "content": self.SYSTEM_PROMPT}]
        
        # Add file context if any
        if self.files:
            file_context = "\n\n".join(f.to_context_string() for f in self.files.values())
            result.append({
                "role": "system",
                "content": f"Loaded files:\n{file_context}"
            })
        
        # Add conversation messages
        for msg in self.messages:
            if msg.role == "assistant" and msg.tool_calls:
                # Assistant message with tool calls
                msg_dict = {
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": tc.type,
                            "function": {
                                "name": tc.name,
                                "arguments": tc.arguments
                            }
                        }
                        for tc in msg.tool_calls
                    ]
                }
                result.append(msg_dict)
            elif msg.role == "tool":
                # Tool result message - must include tool_call_id
                msg_dict = {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id,
                    "content": msg.content or ""
                }
                result.append(msg_dict)
            else:
                # Regular message (user, system, or assistant without tool calls)
                msg_dict = {"role": msg.role}
                if msg.content:
                    msg_dict["content"] = msg.content
                result.append(msg_dict)
        
        return result
    
    def should_compress(self) -> bool:
        """Check if context should be compressed"""
        return self.count_tokens() > self.max_tokens * 0.9
    
    def compress(self, summary: str):
        """Compress old messages into a summary"""
        # Keep only recent messages, summarize older ones
        keep_count = min(10, len(self.messages))
        
        if len(self.messages) > keep_count:
            old_messages = self.messages[:-keep_count]
            self.messages = [
                Message(role="system", content=f"Previous conversation summary: {summary}"),
                *self.messages[-keep_count:]
            ]
