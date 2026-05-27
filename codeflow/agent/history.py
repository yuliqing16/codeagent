"""Session history persistence"""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, asdict
from codeflow.config.paths import get_global_config_dir
import threading


@dataclass
class SessionMessage:
    """A saved message"""
    role: str
    content: str
    timestamp: str = ""
    kind: str = "chat"
    tool_calls: Optional[list[dict]] = None
    tool_call_id: Optional[str] = None
    reasoning_content: Optional[str] = None


@dataclass
class SessionFile:
    """A saved file context"""
    path: str
    content: str
    last_modified: float


@dataclass
class Session:
    """A saved session"""
    id: str
    created_at: str
    updated_at: str
    messages: list[SessionMessage]
    files: list[SessionFile]
    model: str
    title: str = ""
    summary: str = ""
    detailed_summary: str = ""
    cwd: str = ""


class SessionManager:
    """Manages session persistence"""
    
    def __init__(self, max_sessions: int = 50):
        self.history_dir = get_global_config_dir() / "history"
        self.history_dir.mkdir(parents=True, exist_ok=True)
        self.max_sessions = max_sessions
        self._current_session: Optional[Session] = None
        self._lock = threading.Lock()
        self._default_cwd: str = ""
    
    def _validate_session_id(self, session_id: str) -> bool:
        if not session_id:
            return False
        for char in ("/", "\\", ".."):
            if char in session_id:
                return False
        return True

    def set_default_cwd(self, cwd: str):
        """Set the default working directory used when create_session is called without cwd."""
        self._default_cwd = cwd

    def create_session(self, model: str = "", cwd: str = "") -> Session:
        """Create a new session"""
        now = datetime.now().isoformat()
        session_id = now.replace(":", "-").replace(".", "-")
        effective_cwd = cwd or self._default_cwd
        
        self._current_session = Session(
            id=session_id,
            created_at=now,
            updated_at=now,
            messages=[],
            files=[],
            model=model,
            title="",
            cwd=effective_cwd,
        )
        return self._current_session
    
    def get_current_session(self) -> Optional[Session]:
        """Get the current session"""
        return self._current_session
    
    def save_session(self, session: Session = None, title: Optional[str] = None):
        """Save session to disk"""
        if isinstance(session, str) and title is None:
            title = session
            session = None

        session = session or self._current_session
        if not session:
            return

        if not self._validate_session_id(session.id):
            return

        session.updated_at = datetime.now().isoformat()
        if title:
            session.title = title
        
        # Auto-generate title from first user message
        if not session.title and session.messages:
            for msg in session.messages:
                if msg.role == "user":
                    session.title = msg.content[:50] + ("..." if len(msg.content) > 50 else "")
                    break
        
        filepath = self.history_dir / f"{session.id}.json"
        with self._lock:
            with open(filepath, "w") as f:
                json.dump(asdict(session), f, indent=2)
    
    def load_session(self, session_id: str) -> Optional[Session]:
        """Load a session by ID"""
        if not self._validate_session_id(session_id):
            return None
        filepath = self.history_dir / f"{session_id}.json"
        if not filepath.exists():
            return None
        
        try:
            with open(filepath) as f:
                data = json.load(f)
            
            session = Session(
                id=data.get("id", session_id),
                created_at=data.get("created_at", ""),
                updated_at=data.get("updated_at", ""),
                messages=[
                    SessionMessage(
                        role=m.get("role", ""),
                        content=m.get("content", ""),
                        timestamp=m.get("timestamp", ""),
                        kind=m.get("kind", "chat"),
                        tool_calls=m.get("tool_calls"),
                        tool_call_id=m.get("tool_call_id"),
                        reasoning_content=m.get("reasoning_content"),
                    )
                    for m in data.get("messages", [])
                ],
                files=[SessionFile(path=f.get("path", ""), content=f.get("content", ""), last_modified=f.get("last_modified", 0.0)) for f in data.get("files", [])],
                model=data.get("model", ""),
                title=data.get("title", ""),
                summary=data.get("summary", ""),
                detailed_summary=data.get("detailed_summary", ""),
                cwd=data.get("cwd", ""),
            )
            self._current_session = session
            return session
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            from codeflow import debug
            debug.log_error(e, f"Failed to load session {session_id}")
            return None
    
    def list_sessions(self) -> list[dict]:
        """List all saved sessions (metadata only)"""
        sessions = []
        for filepath in sorted(self.history_dir.glob("*.json"), reverse=True):
            # Skip non-session files (e.g. input_prompt.json from input history)
            if filepath.name.startswith("input_"):
                continue
            try:
                with open(filepath) as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    continue
                sessions.append({
                    "id": data["id"],
                    "title": data.get("title", "Untitled"),
                    "created_at": data["created_at"],
                    "updated_at": data["updated_at"],
                    "model": data.get("model", ""),
                    "message_count": len(data.get("messages", [])),
                    "cwd": data.get("cwd", ""),
                })
            except (json.JSONDecodeError, KeyError):
                continue
        
        return sessions[:self.max_sessions]

    def find_last_session_for_cwd(self, cwd: str) -> Optional[str]:
        """Find the most recently updated session for the given working directory.

        Returns the session ID or None if no session matches.
        """
        best_id: Optional[str] = None
        best_updated: str = ""
        for filepath in self.history_dir.glob("*.json"):
            # Skip non-session files (e.g. input_prompt.json from input history)
            if filepath.name.startswith("input_"):
                continue
            try:
                with open(filepath) as f:
                    data = json.load(f)
            except (json.JSONDecodeError, OSError):
                continue
            if not isinstance(data, dict):
                continue
            session_cwd = data.get("cwd", "")
            if not session_cwd or session_cwd != cwd:
                continue
            updated = data.get("updated_at", "")
            if updated > best_updated:
                best_updated = updated
                best_id = data.get("id")
        return best_id
    
    def delete_session(self, session_id: str) -> bool:
        """Delete a session"""
        if not self._validate_session_id(session_id):
            return False
        filepath = self.history_dir / f"{session_id}.json"
        if filepath.exists():
            filepath.unlink()
            if self._current_session and self._current_session.id == session_id:
                self._current_session = None
            return True
        return False
    
    def cleanup_old_sessions(self):
        """Remove sessions beyond the max limit"""
        sessions = self.list_sessions()
        if len(sessions) > self.max_sessions:
            for session in sessions[self.max_sessions:]:
                self.delete_session(session["id"])
    
    def add_message(
        self,
        role: str,
        content: str,
        kind: str = "chat",
        tool_calls: Optional[list] = None,
        tool_call_id: Optional[str] = None,
        reasoning_content: Optional[str] = None,
    ):
        """Add a message to current session"""
        if not self._current_session:
            self.create_session()

        serialized_tool_calls = None
        if tool_calls is not None:
            serialized_tool_calls = []
            for tool_call in tool_calls:
                if hasattr(tool_call, "__dict__"):
                    serialized_tool_calls.append(asdict(tool_call))
                else:
                    serialized_tool_calls.append(dict(tool_call))
        
        self._current_session.messages.append(SessionMessage(
            role=role,
            content=content,
            timestamp=datetime.now().isoformat(),
            kind=kind,
            tool_calls=serialized_tool_calls,
            tool_call_id=tool_call_id,
            reasoning_content=reasoning_content,
        ))

    def set_summary(self, summary: str, detailed_summary: str = ""):
        """Persist conversation summary state for session restore."""
        if not self._current_session:
            self.create_session()

        self._current_session.summary = summary
        self._current_session.detailed_summary = detailed_summary
    
    def add_file(self, path: str, content: str, last_modified: float = 0):
        """Add a file to current session"""
        if not self._current_session:
            self.create_session()
        
        # Check if file already exists
        for f in self._current_session.files:
            if f.path == path:
                f.content = content
                f.last_modified = last_modified
                return
        
        self._current_session.files.append(SessionFile(
            path=path,
            content=content,
            last_modified=last_modified,
        ))
    
    def restore_to_context(self, context_manager) -> int:
        """Restore current session to a ContextManager"""
        if not self._current_session:
            return 0
        
        count = 0
        from codeflow.agent.context import ToolCall

        for msg in self._current_session.messages:
            if getattr(msg, "kind", "chat") != "chat":
                continue
            tool_calls = None
            if msg.tool_calls:
                validated = []
                for tc in msg.tool_calls:
                    if isinstance(tc, dict) and "id" in tc and "name" in tc:
                        validated.append(tc)
                if validated:
                    tool_calls = [ToolCall(**tool_call) for tool_call in validated]
            try:
                context_manager.add_message(
                    msg.role,
                    msg.content,
                    tool_calls=tool_calls,
                    tool_call_id=msg.tool_call_id,
                    reasoning_content=getattr(msg, "reasoning_content", None),
                )
            except TypeError as e:
                if "unexpected keyword argument" not in str(e):
                    raise
                from codeflow import debug
                debug.log_error(e, f"TypeError restoring message with tool_calls in session")
                context_manager.add_message(msg.role, msg.content)
            count += 1

        if self._current_session.summary or self._current_session.detailed_summary:
            context_manager.conversation_layer.set_summary(
                self._current_session.summary,
                detailed_summary=self._current_session.detailed_summary or None,
            )
        
        for file in self._current_session.files:
            context_manager.add_file(file.path, file.content, file.last_modified)
        
        return count
