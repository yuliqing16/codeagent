"""Context management for conversation history and files"""

from dataclasses import dataclass, field
from typing import Optional
import tiktoken


@dataclass
class Message:
    """A single message in the conversation"""
    role: str
    content: str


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
    
    def add_message(self, role: str, content: str):
        """Add a message to the conversation"""
        self.messages.append(Message(role=role, content=content))
    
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
            total += len(self._encoder.encode(msg.content))
        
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
            result.append({"role": msg.role, "content": msg.content})
        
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
