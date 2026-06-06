"""Context management for conversation history and files

Design principles (informed by Claude Code and Codex CLI architectures):

1. **Prefix stability**: KV-cache / prefix-cache hits require byte-identical
   prefixes across requests.  We merge all static system content into a
   single ``system`` message so the prefix is as long and stable as possible.

2. **Micro-compact** (Claude Code Layer 1): Tool results older than a
   configurable turn threshold are silently replaced with a compact summary
   *every turn*, preventing gradual context bloat without a full compress.

3. **Fork-compact** (Claude Code Layer 2): When ``auto_compress`` fires it
   preserves the stable system prefix and only replaces the conversation
   tail with a summary, so the cached prefix is *not* invalidated.

4. **Deterministic ordering**: Files, docs, tools, and overlays are all
   sorted by stable keys (path, name) so the assembled prefix never
   spontaneously reshuffles.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any, Tuple
import asyncio
import math
import time
import os
import platform
from datetime import datetime
import tiktoken
import json

from codeflow.agent.prompt_builder import DEFAULT_SYSTEM_PROMPT, ENVIRONMENT_TEMPLATE

COMPRESS_RETAIN_COUNT = 10

# How many conversation turns to keep tool results before micro-compacting.
# A "turn" here = one (assistant + tool*) group.  Results older than this
# are replaced with a one-line placeholder.
MICRO_COMPACT_AGE_TURNS = 10

# Placeholder used when micro-compact replaces an old tool output.
MICRO_COMPACT_PLACEHOLDER = "[Previous tool output compacted]"

# Placeholder used by the coarser prune_tool_outputs (keeps tool_call_id
# linkage intact while freeing the bulk of tokens).
PRUNE_PLACEHOLDER = "[Tool output pruned to save context]"

COMPRESSION_PROMPT = """Create a detailed summary for continuing this coding session.

Include:
1. **Completed work**: What tasks were finished
2. **Current state**: Files modified, their current status  
3. **In progress**: What is being worked on now
4. **Next steps**: Clear actions to take
5. **Constraints**: User preferences, project requirements
6. **Critical context**: File paths, error messages, architecture decisions

Be concise but preserve enough detail that work can continue seamlessly."""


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
    reasoning_content: Optional[str] = None  # For thinking/reasoning models


@dataclass
class FileContext:
    """Context for a loaded file"""
    path: str
    content: str
    last_modified: float = 0.0
    last_accessed: float = 0.0
    
    def to_context_string(self) -> str:
        return f"--- {self.path} ---\n{self.content}\n--- end ---"


class ContextLayer(ABC):
    """Abstract base class for context layers"""
    
    def __init__(self):
        self._encoder = tiktoken.get_encoding("cl100k_base")

    def encode(self, text: str) -> list:
        """Encode text into tokens using the layer's tokenizer."""
        return self._encoder.encode(text)

    @abstractmethod
    def count_tokens(self) -> int:
        pass

    @abstractmethod
    def render(self, budget: Optional[int] = None) -> List[Dict]:
        pass


class SystemLayer(ContextLayer):
    """Manages system prompts and immutable instructions"""
    
    def __init__(self, prompt: str = ""):
        super().__init__()
        self.prompt = prompt
        self.dynamic_vars: Dict[str, str] = {}

    def set_prompt(self, prompt: str):
        self.prompt = prompt

    def update_vars(self, vars: Dict[str, str]):
        self.dynamic_vars.update(vars)

    def _get_rendered_prompt(self) -> str:
        text = self.prompt
        for k, v in self.dynamic_vars.items():
            # Preserve any literal "${...}" sequences inside the value so that
            # data such as paths or examples are not silently corrupted. We
            # achieve this by doing a single in-place substitution per key.
            text = text.replace(f"${{{k}}}", v)
        return text

    def count_tokens(self) -> int:
        return len(self._encoder.encode(self._get_rendered_prompt()))

    def render(self, budget: Optional[int] = None) -> List[Dict]:
        return [{"role": "system", "content": self._get_rendered_prompt()}]


class ProjectLayer(ContextLayer):
    """Manages file context with deterministic path-based ordering"""
    
    def __init__(self):
        super().__init__()
        self.files: Dict[str, FileContext] = {}

    def add_file(self, path: str, content: str, last_modified: Optional[float] = None):
        timestamp = time.time()
        self.files[path] = FileContext(
            path=path,
            content=content,
            last_modified=timestamp if last_modified is None else last_modified,
            last_accessed=timestamp,
        )

    def remove_file(self, path: str):
        self.files.pop(path, None)

    def get_file(self, path: str) -> Optional[FileContext]:
        if path in self.files:
            self.files[path].last_accessed = time.time()
            return self.files[path]
        return None

    def count_tokens(self) -> int:
        total = 0
        for f in self.files.values():
            total += len(self._encoder.encode(f.to_context_string()))
        return total

    def render(self, budget: Optional[int] = None) -> List[Dict]:
        # Sort files by path for deterministic ordering.  This is critical
        # for KV-cache / prefix-cache hits: ordering by last_accessed would
        # reshuffle files on every read, invalidating the entire cached
        # prefix from the first reordered entry onward.
        sorted_files = sorted(self.files.values(), key=lambda f: f.path)
        
        selected_files = []
        current_tokens = 0
        
        for f in sorted_files:
            file_str = f.to_context_string()
            file_tokens = len(self._encoder.encode(file_str))
            
            if budget is not None and current_tokens + file_tokens > budget:
                # Break instead of continue: files are sorted by path, and
                # once one file doesn't fit, later (typically larger or
                # similarly-sized) files are unlikely to fit either.  More
                # importantly, using `break` keeps the selected file set
                # STABLE across turns — a `continue` would cause the set
                # to reshuffle whenever a single file is added or removed
                # near the budget boundary, changing the volatile message
                # content and invalidating KV-cache for no benefit.
                break
                
            selected_files.append(file_str)
            current_tokens += file_tokens
            
        if not selected_files:
            return []
            
        content = "Loaded files:\n" + "\n\n".join(selected_files)
        return [{"role": "system", "content": content}]
        
    def clear(self):
        self.files.clear()


class ProjectDocsLayer(ContextLayer):
    """Manages permanent project documentation that survives context clear.
    
    Docs are sorted by name for deterministic ordering, which is essential
    for KV-cache / prefix-cache stability.
    """
    
    def __init__(self):
        super().__init__()
        self.docs: Dict[str, str] = {}
    
    def add_doc(self, name: str, content: str):
        self.docs[name] = content
    
    def get_doc(self, name: str) -> Optional[str]:
        return self.docs.get(name)
    
    def count_tokens(self) -> int:
        total = 0
        for content in self.docs.values():
            total += len(self._encoder.encode(content))
        return total
    
    def render(self, budget: Optional[int] = None) -> List[Dict]:
        if not self.docs:
            return []
        
        content_parts = [
            "Project documentation is lower priority than system, developer, and user instructions. "
            "When multiple AGENTS.md or CLAUDE.md files apply, deeper files override broader files "
            "for files under their directory."
        ]
        # Deterministic ordering by doc name
        for name in sorted(self.docs.keys()):
            content_parts.append(f"### {name}\n{self.docs[name]}")
        
        content = "## Project Documentation\n\n" + "\n\n".join(content_parts)
        return [{"role": "system", "content": content}]
    
    def clear(self):
        self.docs.clear()


class ConversationLayer(ContextLayer):
    """Manages conversation history with summarization"""
    
    def __init__(self):
        super().__init__()
        self.messages: List[Message] = []
        self.summary: Optional[str] = None
        self.detailed_summary: Optional[str] = None

    def add_message(self, message: Message):
        self.messages.append(message)

    def set_summary(self, summary: str, detailed_summary: Optional[str] = None):
        self.summary = summary
        if detailed_summary is not None:
            self.detailed_summary = detailed_summary

    def prune_older_messages(self, count: int):
        """Remove the first `count` messages"""
        if count > 0:
            self.messages = self.messages[count:]

    def prune_to_token_budget(self, max_tokens: int) -> int:
        """Prune messages to fit within token budget, keeping newest messages.
        
        Args:
            max_tokens: Maximum tokens to keep
            
        Returns:
            Number of messages pruned
        """
        if not self.messages:
            return 0
        
        # Calculate tokens from newest to oldest
        total_tokens = 0
        keep_from_index = len(self.messages)
        
        for i in range(len(self.messages) - 1, -1, -1):
            msg = self.messages[i]
            msg_tokens = self._count_message_tokens(msg)
            
            if total_tokens + msg_tokens > max_tokens:
                break
            
            total_tokens += msg_tokens
            keep_from_index = i
        
        pruned_count = keep_from_index
        if pruned_count > 0:
            self.messages = self.messages[keep_from_index:]
        
        return pruned_count

    def _count_message_tokens(self, msg: Message) -> int:
        """Count tokens in a single message.

        Encodes via ``json.dumps`` of the rendered dict to match the exact
        byte-level representation sent to the API.  This is critical for
        accurate budget calculations in ``render`` and ``prune_tool_outputs``.
        """
        # Reuse _msg_to_dict for accurate JSON-level token counting
        return len(self._encoder.encode(json.dumps(self._msg_to_dict(msg))))

    def count_tokens(self) -> int:
        total = 0
        if self.summary:
            total += len(self._encoder.encode(f"Previous conversation summary: {self.summary}"))

        # Use json.dumps of rendered dicts for accurate token counting —
        # matches the byte-level representation sent to the API.
        for msg in self.messages:
            total += len(self._encoder.encode(json.dumps(self._msg_to_dict(msg))))
        return total

    def _group_messages(self, messages: List[Message]) -> List[List[Message]]:
        """Group assistant tool calls with their subsequent tool results."""
        groups: List[List[Message]] = []
        consumed_tool_indexes: set[int] = set()
        index = 0

        while index < len(messages):
            if index in consumed_tool_indexes:
                index += 1
                continue

            message = messages[index]
            if message.role == "assistant" and message.tool_calls:
                group = [message]
                expected_ids = [tc.id for tc in message.tool_calls if tc.id]
                expected_set = set(expected_ids)
                matched_tools: dict[str, Message] = {}
                lookahead = index + 1
                while lookahead < len(messages) and len(matched_tools) < len(expected_set):
                    candidate = messages[lookahead]
                    if (
                        candidate.role == "tool"
                        and candidate.tool_call_id in expected_set
                        and candidate.tool_call_id not in matched_tools
                    ):
                        matched_tools[candidate.tool_call_id] = candidate
                        consumed_tool_indexes.add(lookahead)
                    lookahead += 1
                group.extend(
                    matched_tools[tool_call_id]
                    for tool_call_id in expected_ids
                    if tool_call_id in matched_tools
                )
                groups.append(group)
                index += 1
                continue

            groups.append([message])
            index += 1

        return groups

    def render(
        self,
        budget: Optional[int] = None,
        messages: Optional[List[Message]] = None,
    ) -> List[Dict]:
        result = []
        # KV-cache stability: always use the same summary variant.
        # Falling back from detailed_summary to summary based on budget
        # would change the system message content between turns, destroying
        # the cached prefix from the very first message.  Prefer detailed
        # when available; only use regular summary as fallback when no
        # detailed version exists at all.
        if self.detailed_summary:
            result.append({"role": "system", "content": f"Detailed conversation summary:\n{self.detailed_summary}"})
        elif self.summary:
            result.append({"role": "system", "content": f"Previous conversation summary: {self.summary}"})
        
        rendered_msgs: List[Dict] = []
        current_tokens = 0
        if result:
            current_tokens += sum(
                len(self._encoder.encode(m["content"])) for m in result
            )
            
        source_messages = self.messages if messages is None else messages

        for group in reversed(self._group_messages(source_messages)):
            msg_dicts = [self._msg_to_dict(msg) for msg in group]
            msg_tokens = sum(
                len(self._encoder.encode(json.dumps(msg_dict)))
                for msg_dict in msg_dicts
            )
            
            if budget is not None and current_tokens + msg_tokens > budget:
                break

            rendered_msgs = msg_dicts + rendered_msgs
            current_tokens += msg_tokens
            
        return result + rendered_msgs

    def _count_detailed_summary_budget(self) -> int:
        """Estimate tokens needed for detailed summary rendering."""
        if not self.detailed_summary:
            return 0
        return len(self._encoder.encode(f"Detailed conversation summary:\n{self.detailed_summary}")) + 100

    def _msg_to_dict(self, msg: Message) -> Dict:
        if msg.role == "assistant" and msg.tool_calls:
            d: Dict = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": tc.type,
                        "function": {"name": tc.name, "arguments": tc.arguments}
                    } for tc in msg.tool_calls
                ]
            }
            # Only include content when non-empty — many OpenAI-compatible
            # providers reject `content: null` on assistant+tool_calls messages.
            if msg.content:
                d["content"] = msg.content
            # NOTE: reasoning_content is intentionally NOT included in the
            # API request payload.  DeepSeek's official documentation states
            # that reasoning_content (thinking) should NOT be sent back in
            # subsequent requests.  Including it changes the token-level
            # prefix on every request (because reasoning_content differs
            # across turns), which completely destroys KV-cache / prefix-
            # cache hits.
            return d
        elif msg.role == "tool":
            return {
                "role": "tool",
                "tool_call_id": msg.tool_call_id,
                "content": msg.content or ""
            }
        else:
            d = {"role": msg.role}
            if msg.content:
                d["content"] = msg.content
            # reasoning_content intentionally omitted — see comment above
            return d
            
    def clear(self):
        self.messages.clear()
        self.summary = None
        self.detailed_summary = None

    @staticmethod
    def _placeholder_calculate_importance(msg: Message) -> float:
        score = 0.0
        content = msg.content or ""
        if "```" in content:
            score += 2.0
        if any(kw in content.lower() for kw in ["error", "fix", "bug", "implement"]):
            score += 1.0
        if msg.role == "assistant":
            score += 0.5
        if msg.tool_calls:
            score += 1.0
        return score


CONTINUE_PROMPT = "Continue if you have next steps."


_git_repo_cache: dict[str, bool] = {}


def _is_git_repo(path: str) -> bool:
    if path in _git_repo_cache:
        return _git_repo_cache[path]
    current = os.path.abspath(path)
    while True:
        if os.path.exists(os.path.join(current, ".git")):
            _git_repo_cache[path] = True
            return True
        parent = os.path.dirname(current)
        if parent == current:
            _git_repo_cache[path] = False
            return False
        current = parent


class ContextManager:
    """Orchestrates System, Project, and Conversation layers

    Message assembly strategy (inspired by Claude Code's prompt-caching
    architecture):

    **Prefix stability is paramount.**  KV-cache / prefix-cache requires
    byte-identical prefixes.  We therefore merge all system-level content
    into as few ``system`` messages as possible:

    - **[STABLE PREFIX]** One merged system message containing:
      1. Main system prompt (immutable across requests)
      2. Project docs (AGENTS.md / CLAUDE.md – stable within a session)
      3. System overlays (skill injections – sorted by tag for stability)
      4. Environment variables (date may change at midnight)
      5. Volatile content (facts + plan + files + mode) — merged here
         when non-empty, to keep exactly 1 system message

    - **[GROWING]** Conversation history (grows every turn)

    Volatile message is OMITTED when empty so consecutive requests have
    identical message structure.  This is critical for DeepSeek's
    exact-match cache (not prefix-matching like Anthropic).

    Compression strategy (three layers, following Claude Code):
    - **micro_compact** (silent, every turn): Tool outputs older than
      ``MICRO_COMPACT_AGE_TURNS`` are replaced with a placeholder.
    - **auto_compress** (LLM summarisation): Triggered when context
      exceeds the compress threshold; uses fork-compact to preserve
      the stable prefix.
    - **prune_tool_outputs** (coarser): Replaces tool outputs outside
      the protected tail with a minimal placeholder.
    """

    SYSTEM_PROMPT = DEFAULT_SYSTEM_PROMPT
    ENVIRONMENT_TEMPLATE = ENVIRONMENT_TEMPLATE

    def __init__(
        self,
        max_tokens: int = 100000,
        compress_threshold: float = 0.92,
        warn_threshold: float = 0.80,
        prune_protect_tokens: int = 40000,
        prune_minimum_tokens: int = 20000,
        micro_compact_age: int = MICRO_COMPACT_AGE_TURNS,
    ):
        self.max_tokens = max_tokens
        self.compress_threshold = compress_threshold
        self.warn_threshold = warn_threshold
        self.prune_protect_tokens = prune_protect_tokens
        self.prune_minimum_tokens = prune_minimum_tokens
        self.micro_compact_age = micro_compact_age
        
        # Initialize layers
        self.system_layer = SystemLayer()
        self.project_layer = ProjectLayer()
        self.project_docs_layer = ProjectDocsLayer()
        self.conversation_layer = ConversationLayer()
        self.session_facts: dict[tuple[str, str], str] = {}
        self._plan_text: str = ""
        # system_overlays maps an optional tag -> overlay content. Untagged
        # overlays are tracked under the key None and accumulate as a list so
        # ad-hoc additions still work, while tagged overlays (e.g. "skill:foo")
        # replace any existing entry for the same tag and can be cleared.
        # Sorted by tag for deterministic ordering.
        self._system_overlays: list[tuple[Optional[str], str]] = []

        # Load default system prompt (stable, without environment variables)
        self.system_layer.set_prompt(self.SYSTEM_PROMPT)

        # Environment variables are rendered into the merged system message
        # but only updated when values actually change, to avoid unnecessary
        # cache invalidation.
        self._env_vars: Dict[str, str] = {}
        self._last_env_date: str = ""

        self._rendered_tokens_cache: Optional[int] = None
        # Track the number of messages seen at the last micro_compact run.
        # micro_compact mutates existing tool messages (replaces their content
        # with a placeholder), which changes the byte-level content of messages
        # that the API may already have cached in its KV-cache.  If we run
        # micro_compact on every build_messages() call within the same turn,
        # the second call will see the *already-compacted* messages and
        # (correctly) not re-compact them – but the first call already
        # changed them, so the prefix that was cached from the previous
        # API request is now invalid.  By tracking how many messages were
        # present at the last compact, we ensure compact only fires once
        # per batch of new messages, preserving cache hits.
        self._micro_compact_last_msg_count: int = 0
        # Track the number of messages seen at the last prune_tool_outputs run.
        # Same rationale as _micro_compact_last_msg_count: prune mutates
        # existing tool messages, which would invalidate KV-cache hits if
        # it fires on a request that re-uses an already-sent prefix.
        self._prune_last_msg_count: int = 0
        self._needs_warmup: bool = False
        self._last_rendered_messages: Optional[list[dict]] = None
        self._recent_response_lengths: list[int] = []
        self._output_reserve_min = 2048
        self._output_reserve_max = 8192
        self.last_overflow: Optional[str] = None
        self._compact_check_depth = 0
    
    def add_message(
        self,
        role: str,
        content: Optional[str] = None,
        tool_calls: Optional[list[ToolCall]] = None,
        tool_call_id: Optional[str] = None,
        reasoning_content: Optional[str] = None,
    ):
        """Add a message to the conversation"""
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self.conversation_layer.add_message(Message(
            role=role,
            content=content,
            tool_calls=tool_calls,
            tool_call_id=tool_call_id,
            reasoning_content=reasoning_content,
        ))

    def record_response_length(self, token_count: int):
        self._recent_response_lengths.append(token_count)
        if len(self._recent_response_lengths) > 10:
            self._recent_response_lengths = self._recent_response_lengths[-10:]

    def _get_output_reserve(self) -> int:
        if not self._recent_response_lengths:
            return 4096
        sorted_lengths = sorted(self._recent_response_lengths)
        p95_index = max(0, min(len(sorted_lengths) - 1, math.ceil(len(sorted_lengths) * 0.95) - 1))
        p95 = sorted_lengths[p95_index]
        reserve = int(p95 * 1.2)
        return max(self._output_reserve_min, min(self._output_reserve_max, reserve))
    
    def add_file(self, path: str, content: str, last_modified: float = 0.0):
        """Add a file to the context"""
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self.project_layer.add_file(path, content, last_modified=last_modified or None)
    
    def add_project_doc(self, name: str, content: str):
        """Add a permanent project document such as AGENTS.md or CLAUDE.md.

        KV-cache optimisation: skip cache invalidation when the doc content
        is unchanged.  Tools (Bash, Read, Edit, …) call ``load_project_docs_for_path``
        on every execution, which re-reads AGENTS.md.  If the file hasn't
        changed, the merged system message stays byte-identical and the
        API-side prefix cache should still hit.  Invalidating
        ``_last_rendered_messages`` unnecessarily forces a full rebuild
        and may introduce subtle byte-level differences.
        """
        if self.project_docs_layer.docs.get(name) == content:
            return  # Content unchanged — skip invalidation
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self.project_docs_layer.add_doc(name, content)

    def add_system_overlay(self, content: str, tag: Optional[str] = None):
        """Add a persistent system overlay outside conversation history.

        When `tag` is provided, any previous overlay with the same tag is
        replaced. Untagged overlays are deduplicated by content.

        Overlays are kept sorted by tag for deterministic ordering in the
        merged system message.
        """
        if not content:
            return
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        if tag is not None:
            # replace previous tagged entry, if any
            self._system_overlays = [
                (t, c) for (t, c) in self._system_overlays if t != tag
            ]
            self._system_overlays.append((tag, content))
            # Re-sort by tag for stable ordering
            self._system_overlays.sort(key=lambda x: (x[0] or ""))
            return
        if any(t is None and c == content for (t, c) in self._system_overlays):
            return
        self._system_overlays.append((None, content))

    def clear_system_overlay(self, tag: str) -> bool:
        """Remove the overlay associated with `tag` if present."""
        before = len(self._system_overlays)
        self._system_overlays = [
            (t, c) for (t, c) in self._system_overlays if t != tag
        ]
        removed = len(self._system_overlays) != before
        if removed:
            self._rendered_tokens_cache = None
            self._last_rendered_messages = None
        return removed

    @property
    def system_overlays(self) -> list[str]:
        """Read-only view of the active overlay contents (in tag-sorted order)."""
        return [c for (_, c) in self._system_overlays]
    
    def remove_file(self, path: str):
        """Remove a file from context"""
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self.project_layer.remove_file(path)
    
    def clear(self):
        """Clear all messages and files (except project docs)"""
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self._micro_compact_last_msg_count = 0
        self._prune_last_msg_count = 0
        self._needs_warmup = False
        self.conversation_layer.clear()
        self.project_layer.clear()
        self._system_overlays.clear()
        self.session_facts.clear()
        self._plan_text = ""

    def _invalidate_rendered_cache(self) -> None:
        """Mark that message structure has changed and cache needs rebuilding."""
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self._needs_warmup = True

    def _clear_warmup_flag(self) -> None:
        """Clear the warmup flag after a warmup request has been sent."""
        self._needs_warmup = False

    def record_fact(self, category: str, key: str, value: str) -> None:
        """Record a compact structured fact that should survive summarization."""
        if not category or not key:
            return
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self.session_facts[(category, key)] = value

    def set_plan_text(self, text: str) -> None:
        """Set or clear the plan reminder text injected into the volatile
        system message.  Unlike overlays (which live in the stable prefix
        and invalidate the entire KV-cache on change), plan text is placed
        in the volatile message that already changes every turn, so
        updating it costs no extra cache invalidation.

        Skips cache invalidation when text is unchanged to preserve
        KV-cache / prefix-cache hits across turns with no plan changes.
        """
        if text == self._plan_text:
            return
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self._plan_text = text

    def _render_facts(self) -> str:
        """Render session facts as a text block for inclusion in the merged
        system message.  Returns empty string if no facts."""
        if not self.session_facts:
            return ""
        lines = ["Session facts:"]
        for (category, key), value in sorted(self.session_facts.items()):
            lines.append(f"- {category}:{key} = {value}")
        return "\n".join(lines)
    
    def count_tokens(self) -> int:
        """Count total tokens in context.

        Uses ``json.dumps`` for conversation messages to match the exact
        byte-level representation sent to the API (same encoding used by
        ``build_messages``).  Previously this method counted raw string
        tokens only, underestimating by 5-15% due to JSON overhead
        (role keys, braces, quotes, tool_call structure).  That gap caused
        ``should_compress`` / ``_should_compact`` to trigger too late,
        risking context overflow.
        """
        overlay_tokens = sum(
            len(self.system_layer._encoder.encode(content))
            for content in self.system_overlays
        )
        fact_tokens = sum(
            len(self.system_layer._encoder.encode(f"{category}:{key} = {value}"))
            for (category, key), value in self.session_facts.items()
        )
        env_tokens = len(self.system_layer._encoder.encode(
            "".join(m["content"] for m in self._render_env_message())
        ))
        # Stable prefix: system prompt rendered as JSON message
        stable_msg = self.system_layer.render()[0]
        stable_tokens = len(self.system_layer._encoder.encode(json.dumps(stable_msg)))
        return (
            stable_tokens
            + overlay_tokens
            + env_tokens
            + fact_tokens
            + (len(self.system_layer._encoder.encode(self._plan_text)) if self._plan_text else 0)
            + self.project_layer.count_tokens()
            + self.project_docs_layer.count_tokens()
            + self.conversation_layer.count_tokens()
        )
    
    def _update_env_vars(self) -> None:
        """Update environment variables, but only when values actually change.

        This avoids unnecessary cache invalidation: the environment message is
        part of the prefix, so any byte-level change would break KV-cache hits.

        When env vars DO change, both caches are invalidated so that
        ``_last_rendered_messages`` (which includes the old env text) is
        rebuilt with the new values.  Without this, a date change at
        midnight would leave the stale date in the cached messages.
        """
        new_vars = {
            "Working directory": os.getcwd(),
            "Today's date": datetime.now().strftime("%Y-%m-%d"),
            "Is directory a git repo": "Yes" if _is_git_repo(os.getcwd()) else "No",
            "Platform": platform.system().lower(),
        }
        if new_vars != self._env_vars:
            self._env_vars = new_vars
            self._rendered_tokens_cache = None
            self._last_rendered_messages = None

    def _render_env_message(self) -> list[dict]:
        """Render environment variables into a system message.

        Returns a list with zero or one element, making it easy to extend
        or omit.
        """
        if not self._env_vars:
            return []
        text = self.ENVIRONMENT_TEMPLATE
        for k, v in self._env_vars.items():
            text = text.replace(f"${{{k}}}", v)
        return [{"role": "system", "content": text}]

    def _render_env_text(self) -> str:
        """Render environment variables as plain text for merging."""
        msgs = self._render_env_message()
        return msgs[0]["content"] if msgs else ""

    # ------------------------------------------------------------------
    # Micro-compact (Claude Code Layer 1)
    # ------------------------------------------------------------------

    def micro_compact(self, *, force: bool = False) -> int:
        """Replace old tool outputs with compact placeholders.

        Tool results that belong to a conversation turn more than
        ``micro_compact_age`` turns ago are silently replaced with a
        one-line placeholder.  This prevents gradual context bloat
        without the cost of a full LLM summarisation pass.

        **Cache-safety**: micro_compact *mutates* existing message content,
        which changes the byte-level representation of messages the API
        may already have in its KV-cache.  To avoid invalidating cached
        prefixes, we skip compacting when no new messages have been added
        since the last run.  Pass ``force=True`` to override this guard
        (e.g. for explicit /compact commands).

        Returns the number of messages compacted.
        """
        messages = self.conversation_layer.messages
        if not messages:
            return 0

        # Skip if no new messages have been added since the last compact.
        # This prevents mutating already-sent messages that the API has
        # cached, which would destroy KV-cache / prefix-cache hits.
        msg_count = len(messages)
        if not force and msg_count == self._micro_compact_last_msg_count:
            return 0

        # Budget-driven precondition: only compact when context exceeds 80% of budget.
        # Below this threshold, compacting would destroy cache hits for marginal gain.
        if not force and not self._should_compact():
            self._micro_compact_last_msg_count = msg_count
            return 0

        # Identify turn boundaries (assistant messages start a new turn).
        # We count "tool-call turns" only: assistant+tool_calls followed
        # by its tool results.
        turn_starts: list[int] = []
        for i, msg in enumerate(messages):
            if msg.role == "assistant" and msg.tool_calls:
                turn_starts.append(i)

        if len(turn_starts) <= self.micro_compact_age:
            # Not enough turns to compact, but record that we've seen
            # this many messages so we don't re-check on the next call.
            self._micro_compact_last_msg_count = msg_count
            return 0  # Not enough turns to compact

        # Tool results before this turn index are eligible.
        cutoff_turn_idx = len(turn_starts) - self.micro_compact_age
        cutoff_msg_idx = turn_starts[cutoff_turn_idx]

        compacted = 0
        for i in range(cutoff_msg_idx):
            msg = messages[i]
            if (
                msg.role == "tool"
                and msg.content
                and msg.content != MICRO_COMPACT_PLACEHOLDER
                and msg.content != PRUNE_PLACEHOLDER
            ):
                msg.content = MICRO_COMPACT_PLACEHOLDER
                compacted += 1

        if compacted:
            self._rendered_tokens_cache = None
            self._last_rendered_messages = None
            self._needs_warmup = True

        # Record how many messages we've seen so we don't re-compact
        # the same batch on the next build_messages() call.
        self._micro_compact_last_msg_count = msg_count
        return compacted

    # ------------------------------------------------------------------
    # build_messages – main assembly
    # ------------------------------------------------------------------

    def build_messages(
        self,
        pending_messages: Optional[List[Message]] = None,
        extra_system_prompts: Optional[List[str]] = None,
    ) -> list[dict]:
        """Build messages list for API call.

        The assembly strategy is optimised for KV-cache / prefix-cache hit
        rates.  System content is split into stable and volatile layers so
        that frequently-changing content does not invalidate the cache for
        the stable prefix:

        1. **[STABLE PREFIX]** – one ``system`` message containing:
           - Main system prompt (immutable)
           - Project docs (stable within a session)
           - System overlays (sorted by tag, change infrequently)
           - Environment variables (date may change at midnight)
           - Volatile content (facts + plan + files + mode) — merged here
             when non-empty, to keep exactly 1 system message

        2. **[GROWING]** Conversation history (grows every turn)

        The volatile message is OMITTED when empty so that consecutive
        requests have identical message structure (1 system + user +
        conversation).  This is critical for DeepSeek's exact-match cache.

        Before assembling, we run micro-compact to silently shrink old
        tool outputs.  prune_tool_outputs is also guarded by a message-count
        check to avoid mutating already-sent messages that the API has cached.
        """
        # 0. Micro-compact old tool outputs (Claude Code Layer 1)
        if self._should_compact():
            self.micro_compact()

        # 1. Update environment variables (only when values actually change)
        self._update_env_vars()

        # 2. Allocate Budget
        OUTPUT_RESERVE = self._get_output_reserve()
        available_input = self.max_tokens - OUTPUT_RESERVE

        # System gets priority
        extra_system_prompts = [prompt for prompt in (extra_system_prompts or []) if prompt]

        # Incremental reuse: if no destructive changes since last build and no
        # pending messages or mode overlay changes, return cached messages.
        if (self._last_rendered_messages is not None
                and not self._needs_warmup
                and not pending_messages
                and not extra_system_prompts):
            return self._last_rendered_messages

        system_overlays = [prompt for prompt in self.system_overlays if prompt]
        env_text = self._render_env_text()
        facts_text = self._render_facts()
        env_tokens = len(self.system_layer._encoder.encode(env_text)) if env_text else 0
        facts_tokens = len(self.system_layer._encoder.encode(facts_text)) if facts_text else 0
        extra_system_tokens = sum(
            len(self.system_layer._encoder.encode(prompt))
            for prompt in [*system_overlays, *extra_system_prompts]
        )
        # Count tokens for the STABLE PREFIX only.  Facts and extra_system
        # prompts live in the VOLATILE message (appended after conversation
        # history), not in the merged system message.  Including them here
        # over-estimates system tokens, shrinking the conversation budget
        # unnecessarily.  Project docs ARE part of the stable prefix but
        # were previously omitted, under-estimating system tokens and
        # allowing the conversation to overshoot the token limit.
        docs_tokens = self.project_docs_layer.count_tokens()
        system_tokens = (
            self.system_layer.count_tokens()
            + docs_tokens
            + extra_system_tokens
            + env_tokens
        )

        # Project gets up to 30% of remaining
        remaining_after_system = max(0, available_input - system_tokens)
        project_budget = int(remaining_after_system * 0.3)

        # Conversation gets the rest
        conversation_budget = remaining_after_system - project_budget

        # 3. Merge all stable system content into a single system message.
        #    This maximises the cacheable prefix length.
        merged_parts: list[str] = []

        # [SEMI-STABLE] Environment – only changes at midnight or dir switch.
        # Keep it first so models see the actual workspace before any tool
        # policy or project instructions that mention relative paths.
        if env_text:
            merged_parts.append(env_text)

        # [STABLE] Main system prompt – byte-identical across requests
        main_prompt = self.system_layer.render()[0]["content"]
        if main_prompt:
            merged_parts.append(main_prompt)

        # [STABLE] Project docs – change only at session start
        docs_msgs = self.project_docs_layer.render()
        if docs_msgs:
            merged_parts.append(docs_msgs[0]["content"])

        # [SEMI-STABLE] System overlays – sorted by tag for determinism
        for overlay in system_overlays:
            merged_parts.append(overlay)

        # [VOLATILE] Session facts – may grow with each tool call.
        # NOTE: facts are intentionally NOT placed inside the merged stable
        # prefix.  They change on nearly every tool-call turn, and any
        # byte-level change inside the merged system message would
        # invalidate the entire KV-cache / prefix-cache.  By keeping them
        # in a separate system message placed *after* the stable prefix,
        # we ensure that the (expensive) stable prefix stays cached while
        # only the small facts message misses the cache.
        facts_parts: list[str] = []
        if facts_text:
            facts_parts.append(facts_text)

        # [VOLATILE] Active plan state – refreshed by the Agent before
        # each request.  Placed in the volatile message alongside facts
        # so that plan updates never invalidate the stable prefix cache.
        if self._plan_text:
            facts_parts.append(self._plan_text)

        # [VOLATILE] Loaded files – may be added/removed
        file_msgs = self.project_layer.render(budget=project_budget)
        if file_msgs:
            facts_parts.append(file_msgs[0]["content"])

        # Cache-aware layout: volatile content (facts + plan + files + mode)
        # is placed at the END of the messages array, AFTER conversation
        # history.  This way, when volatile content changes between requests,
        # only the last message is invalidated — the stable prefix [0],
        # user message [1], and all old conversation [2..N-1] remain cached.
        #
        # Layout:
        #   [0] system: stable prefix (prompt + docs + overlays + env)
        #   [1..N-1] conversation history (user + assistant + tool)
        #   [N] system: volatile (facts + plan + files + mode)
        #
        # Previous layout put volatile at position [1], which meant any
        # volatile change invalidated the entire prefix from position [1]
        # onward (~70K tokens).  Now only the last small message is affected.
        volatile_parts = list(facts_parts)
        if extra_system_prompts:
            volatile_parts.append("\n\n".join(extra_system_prompts))
        volatile_content = "\n\n".join(volatile_parts) if volatile_parts else ""

        # [STABLE PREFIX] One merged system message — byte-identical across
        # requests.  Maximises the cacheable prefix length.
        messages: list[dict] = []
        if merged_parts:
            stable_content = "\n\n".join(merged_parts)
            messages.append({
                "role": "system",
                "content": stable_content,
            })
            # Log a short hash of the stable prefix so we can verify
            # byte-identical content across requests in debug logs.
            # This helps diagnose unexpected KV-cache misses.
            import hashlib
            prefix_hash = hashlib.md5(stable_content.encode()).hexdigest()[:8]
            from codeflow import debug as _debug
            _debug.log(f"Stable prefix hash: {prefix_hash} ({len(stable_content)} chars)")

        # [CONVERSATION] user + assistant + tool messages
        source_messages = self.conversation_layer.messages
        if pending_messages:
            source_messages = [*source_messages, *pending_messages]
        messages.extend(
            self.conversation_layer.render(
                budget=conversation_budget,
                messages=source_messages,
            )
        )

        # [VOLATILE] facts + plan + files + mode — only emitted when
        # non-empty.  DeepSeek's cache uses full-prompt exact matching
        # (not prefix matching), so every extra message changes the
        # messages array and breaks the cache.  By omitting the volatile
        # message when empty, consecutive requests have identical message
        # structure (1 system + user + conversation), maximizing cache hits.
        #
        # When volatile HAS content (facts/plan/files), append it at the END
        # of the messages array.  This keeps message[0] (stable prefix) and
        # all conversation messages byte-identical — only the last message
        # differs.  DeepSeek's cache can match on the shared prefix of
        # consecutive requests, maximizing cache hits.
        if volatile_content:
            messages.append({
                "role": "system",
                "content": volatile_content,
            })

        rendered_tokens = sum(
            len(self.system_layer._encoder.encode(json.dumps(m)))
            for m in messages
        )
        if self.count_tokens() > rendered_tokens and rendered_tokens > 0:
            dropped = self.count_tokens() - rendered_tokens
            self.last_overflow = f"Context overflow: dropped ~{dropped} tokens from older messages"
        else:
            self.last_overflow = None

        # Cache rendered messages for incremental reuse.
        # Only cache when there are no pending/extra messages (which are
        # per-turn and would make the cache stale).
        if not pending_messages and not extra_system_prompts:
            self._last_rendered_messages = messages

        return messages

    def get_context_status(self) -> Dict[str, Any]:
        """Get current context status for UI display.
        
        Returns:
            Dict with context usage information
        """
        total_tokens = self.count_tokens()
        usage_percent = (total_tokens / self.max_tokens) * 100 if self.max_tokens > 0 else 0
        
        return {
            "total_tokens": total_tokens,
            "max_tokens": self.max_tokens,
            "usage_percent": usage_percent,
            "is_warning": self.should_warn_compression(),
            "should_compress": self.should_compress(),
            "message_count": len(self.conversation_layer.messages),
            "has_summary": self.conversation_layer.summary is not None,
        }

    def count_rendered_tokens(
        self,
        pending_messages: Optional[List[Message]] = None,
        extra_system_prompts: Optional[List[str]] = None,
    ) -> int:
        """Count tokens for the exact payload that would be sent to the model."""
        if pending_messages is None and extra_system_prompts is None and self._rendered_tokens_cache is not None:
            return self._rendered_tokens_cache
        messages = self.build_messages(
            pending_messages=pending_messages,
            extra_system_prompts=extra_system_prompts,
        )
        total = sum(
            len(self.system_layer._encoder.encode(json.dumps(message)))
            for message in messages
        )
        if pending_messages is None and extra_system_prompts is None:
            self._rendered_tokens_cache = total
        return total
    
    def prune_tool_outputs(
        self,
        protect_tokens: Optional[int] = None,
        min_prune_tokens: Optional[int] = None,
        force: bool = False,
    ) -> int:
        """Prune old tool outputs from conversation (coarser than micro-compact).

        Scans backward through tool calls and prunes outputs beyond the
        protection threshold if enough tokens can be freed.
        
        Like micro_compact, this method mutates existing tool messages
        (replaces their content with a placeholder).  To avoid destroying
        KV-cache / prefix-cache hits, we skip pruning when no new messages
        have been added since the last run.  Pass ``force=True`` to override
        this guard (e.g. for explicit /compact commands).
        
        Args:
            protect_tokens: Tokens to protect at end of conversation (default: 40000)
            min_prune_tokens: Minimum tokens to prune before action (default: 20000)
            force: Skip the msg-count guard (use for explicit /compact)
            
        Returns:
            Number of tokens pruned
        """
        protect_tokens = protect_tokens or self.prune_protect_tokens
        min_prune_tokens = min_prune_tokens or self.prune_minimum_tokens
        
        messages = self.conversation_layer.messages
        if not messages:
            return 0

        # Skip if no new messages have been added since the last prune.
        # This prevents mutating already-sent messages that the API has
        # cached, which would destroy KV-cache / prefix-cache hits.
        msg_count = len(messages)
        if not force and msg_count == self._prune_last_msg_count:
            return 0

        # Budget-driven precondition: only prune when context is actually near limit.
        if not force and not self._should_compact(ratio=0.90):
            self._prune_last_msg_count = msg_count
            return 0
        
        # Calculate total tokens from end
        total_tokens = 0
        protected_boundary = len(messages)
        
        for i in range(len(messages) - 1, -1, -1):
            msg = messages[i]
            msg_tokens = self.conversation_layer._count_message_tokens(msg)
            
            if total_tokens + msg_tokens > protect_tokens:
                protected_boundary = i
                break
            
            total_tokens += msg_tokens
        
        # Find tool output messages to prune (before protected boundary)
        prunable_tokens = 0
        prune_indices = []
        
        for i in range(protected_boundary):
            msg = messages[i]
            if msg.role == "tool" and msg.content and msg.content not in (
                PRUNE_PLACEHOLDER,
                MICRO_COMPACT_PLACEHOLDER,
            ):
                msg_tokens = self.conversation_layer._count_message_tokens(msg)
                prunable_tokens += msg_tokens
                prune_indices.append(i)
        
        # Only prune if we meet minimum threshold
        if prunable_tokens < min_prune_tokens:
            self._prune_last_msg_count = msg_count
            return 0
        
        # Replace tool result content with placeholder to save tokens.
        for idx in prune_indices:
            msg = messages[idx]
            if msg.content and msg.content not in (
                PRUNE_PLACEHOLDER,
                MICRO_COMPACT_PLACEHOLDER,
            ):
                msg.content = PRUNE_PLACEHOLDER

        # Force re-render so callers observe the smaller payload immediately.
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self._needs_warmup = True

        # Record how many messages we've seen so we don't re-prune
        # the same batch on the next build_messages() call.
        self._prune_last_msg_count = msg_count
        return prunable_tokens

    def should_compress(self) -> bool:
        """Check if context should be compressed"""
        return self.count_rendered_tokens() > self.max_tokens * self.compress_threshold
    
    def should_warn_compression(self) -> bool:
        """Check if we should warn user about approaching compression"""
        return self.count_rendered_tokens() > self.max_tokens * self.warn_threshold

    def _should_compact(self, ratio: Optional[float] = None) -> bool:
        """Check if compression should trigger based on budget usage.

        When ``ratio`` is not provided, computes the ratio of rendered tokens
        to max_tokens.  Returns True when the ratio exceeds 0.8 (80%).
        """
        if ratio is None:
            if self._compact_check_depth > 0:
                return False
            self._compact_check_depth += 1
            try:
                # Use cached token count if available to avoid recursion
                # (build_messages calls micro_compact, which calls _should_compact)
                if self._rendered_tokens_cache is not None:
                    ratio = self._rendered_tokens_cache / self.max_tokens
                else:
                    # Estimate without triggering build_messages
                    ratio = self.count_tokens() / self.max_tokens
            except ZeroDivisionError:
                return False
            finally:
                self._compact_check_depth -= 1
        return ratio >= 0.80

    def _summary_token_limit(self) -> int:
        """Maximum tokens retained for accumulated compression summaries."""
        return max(256, int(self.max_tokens * 0.10))

    def _count_summary_tokens(self, text: str) -> int:
        return len(self.conversation_layer._encoder.encode(text))

    def _trim_summary_to_token_limit(self, summary: str, max_tokens: int) -> str:
        tokens = self.conversation_layer._encoder.encode(summary)
        if len(tokens) <= max_tokens:
            return summary
        return self.conversation_layer._encoder.decode(tokens[-max_tokens:])

    def _merge_summary_with_limit(self, existing: str, summary: str) -> str:
        summary = summary.strip()
        if not existing:
            return self._trim_summary_to_token_limit(summary, self._summary_token_limit())

        limit = self._summary_token_limit()
        parts = [part.strip() for part in existing.split("\n\n") if part.strip()]
        parts.append(summary)

        kept: list[str] = []
        for part in reversed(parts):
            candidate_parts = [part, *kept]
            candidate = "\n\n".join(candidate_parts)
            if self._count_summary_tokens(candidate) <= limit:
                kept.insert(0, part)
                continue
            if not kept:
                kept = [self._trim_summary_to_token_limit(part, limit)]
            break
        return "\n\n".join(kept)

    def _build_compression_messages(
        self,
        messages: List[Message],
        custom_instructions: Optional[str] = None,
    ) -> List[Dict]:
        """Build messages for compression API call.
        
        Args:
            messages: Messages to compress
            custom_instructions: Optional custom compression instructions
            
        Returns:
            List of message dicts for API call
        """
        prompt = COMPRESSION_PROMPT
        if custom_instructions:
            prompt = f"{prompt}\n\nAdditional instructions:\n{custom_instructions}"
        
        summary_messages = [{"role": "system", "content": prompt}]
        
        for msg in messages:
            if msg.role == "assistant" and msg.tool_calls:
                tool_names = [tc.name for tc in msg.tool_calls]
                summary_messages.append({
                    "role": "assistant",
                    "content": f"[Used tools: {', '.join(tool_names)}]"
                })
            elif msg.role == "tool":
                content = msg.content or ""
                if len(content) > 500:
                    content = content[:500] + "...[truncated]"
                summary_messages.append({
                    "role": "assistant",
                    "content": f"[Tool result for {msg.tool_call_id or 'unknown'}]\n{content}"
                })
            else:
                summary_messages.append({
                    "role": msg.role,
                    "content": msg.content or ""
                })
        
        return summary_messages

    def _get_messages_within_budget(self, max_tokens: int) -> List[Message]:
        """Get messages that fit within token budget, prioritizing newest.
        
        Args:
            max_tokens: Maximum tokens for messages
            
        Returns:
            List of messages that fit within budget
        """
        messages = self.conversation_layer.messages
        if not messages:
            return []
        
        result = []
        total_tokens = 0
        
        # Iterate from newest to oldest
        for msg in reversed(messages):
            msg_tokens = self.conversation_layer._count_message_tokens(msg)
            
            # Always include at least one message if budget is reasonable
            if total_tokens + msg_tokens > max_tokens and result:
                break
            
            result.insert(0, msg)
            total_tokens += msg_tokens
        
        return result

    async def auto_compress(
        self,
        model_client,
        custom_instructions: Optional[str] = None,
        max_retries: int = 3,
        add_continue_prompt: bool = True,
    ) -> str:
        """Automatically compress context using LLM summarisation.

        Implements fork-compact (Claude Code Layer 2): the stable system
        prefix is *not* touched – only the conversation tail is replaced
        with a summary, preserving the cacheable prefix.

        - Retry logic with exponential backoff
        - Custom compression instructions
        - Continue prompt after compression
        - Token-based message retention
        
        Args:
            model_client: LLM client for generating summary
            custom_instructions: Optional custom compression instructions
            max_retries: Maximum retry attempts (default: 3)
            add_continue_prompt: Add "continue" prompt after compression (default: True)
            
        Returns:
            The generated summary string
        """
        messages = self.conversation_layer.messages
        if len(messages) <= 2:
            return ""
        
        # Determine how many messages to keep.
        # Keep at most 50% of messages, but at least 2.
        keep_count = max(2, len(messages) // 2)
        
        if keep_count >= len(messages):
            return ""
        
        to_summarize = messages[:-keep_count]
        
        # Build compression messages
        summary_messages = self._build_compression_messages(
            to_summarize,
            custom_instructions=custom_instructions,
        )
        
        # Retry logic with exponential backoff (like Codex)
        summary = ""
        last_error = None
        
        for attempt in range(max_retries):
            try:
                summary = await model_client.complete(summary_messages)
                if summary:
                    break
            except Exception as e:
                last_error = e
                if attempt < max_retries - 1:
                    # Exponential backoff: 1s, 2s, 4s, ...
                    wait_time = 2 ** attempt
                    await asyncio.sleep(wait_time)
        
        if not summary:
            if last_error:
                from codeflow import debug
                debug.log_error(last_error, "Compression failed after retries")
            return ""
        
        # Update conversation with summary.
        # The summary is rendered as a system message at the start of
        # the conversation layer, so the stable prefix above it remains
        # byte-identical → fork-compact preserves KV-cache hits.
        existing = self.conversation_layer.summary or ""
        self.conversation_layer.summary = self._merge_summary_with_limit(
            existing,
            summary,
        )

        # Prune old messages
        self.conversation_layer.prune_older_messages(len(to_summarize))

        # Render token cache must be invalidated so subsequent
        # should_compress() / count_rendered_tokens() observe the new state.
        self._rendered_tokens_cache = None
        self._last_rendered_messages = None
        self._needs_warmup = True

        # Reset compaction guards so micro_compact / prune don't fire
        # immediately on the next turn just because the message count
        # changed (it always does after compression).  Without this reset,
        # the stale counter would see msg_count != last_count and run
        # compaction on freshly-compressed messages, destroying the new
        # prefix that the warmup request just cached.
        self._micro_compact_last_msg_count = len(self.conversation_layer.messages)
        self._prune_last_msg_count = len(self.conversation_layer.messages)

        # Add continue prompt (OpenCode style)
        if add_continue_prompt:
            self.add_message("user", CONTINUE_PROMPT)

        return summary

    def compress(self, summary: str):
        """Compress old messages into a summary
        
        Args:
            summary: Summary text to use
        """
        self.conversation_layer.set_summary(summary)
        if len(self.conversation_layer.messages) > COMPRESS_RETAIN_COUNT:
            self.conversation_layer.messages = self.conversation_layer.messages[-COMPRESS_RETAIN_COUNT:]
        self._rendered_tokens_cache = None
    
    # Delegate messages property for compatibility with tests
    @property
    def messages(self) -> List[Message]:
        return self.conversation_layer.messages

    # Delegate files property for compatibility with tests
    @property
    def files(self) -> Dict[str, FileContext]:
        return self.project_layer.files
