"""Context management for conversation history and files"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any, Tuple
import math
import time
import os
from datetime import datetime
import tiktoken
import json

COMPRESS_RETAIN_COUNT = 10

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
    """Manages file context with LRU eviction"""
    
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
        # Sort files by last_accessed (most recent first)
        sorted_files = sorted(self.files.values(), key=lambda f: f.last_accessed, reverse=True)
        
        selected_files = []
        current_tokens = 0
        
        for f in sorted_files:
            file_str = f.to_context_string()
            file_tokens = len(self._encoder.encode(file_str))
            
            if budget is not None and current_tokens + file_tokens > budget:
                continue
                
            selected_files.append(file_str)
            current_tokens += file_tokens
            
        if not selected_files:
            return []
            
        content = "Loaded files:\n" + "\n\n".join(selected_files)
        return [{"role": "system", "content": content}]
        
    def clear(self):
        self.files.clear()


class ProjectDocsLayer(ContextLayer):
    """Manages permanent project documentation (e.g., AGENTS.md) that survives context clear"""
    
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
        
        content_parts = []
        for name, content in self.docs.items():
            content_parts.append(f"### {name}\n{content}")
        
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
        """Count tokens in a single message"""
        total = len(self._encoder.encode(msg.role or ""))
        if msg.content:
            total += len(self._encoder.encode(msg.content))
        if msg.tool_calls:
            for tc in msg.tool_calls:
                total += len(self._encoder.encode(tc.name or ""))
                total += len(self._encoder.encode(tc.arguments or ""))
        return total

    def count_tokens(self) -> int:
        total = 0
        if self.summary:
            total += len(self._encoder.encode(f"Previous conversation summary: {self.summary}"))
            
        for msg in self.messages:
            total += len(self._encoder.encode(msg.role or ""))
            if msg.content:
                total += len(self._encoder.encode(msg.content))
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    total += len(self._encoder.encode(tc.name or ""))
                    total += len(self._encoder.encode(tc.arguments or ""))
        return total

    def _group_messages(self, messages: List[Message]) -> List[List[Message]]:
        """Group assistant tool calls with their subsequent tool results."""
        groups: List[List[Message]] = []
        index = 0

        while index < len(messages):
            message = messages[index]
            if message.role == "assistant" and message.tool_calls:
                group = [message]
                index += 1
                while index < len(messages) and messages[index].role == "tool":
                    group.append(messages[index])
                    index += 1
                groups.append(group)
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
        if self.detailed_summary and budget is not None and budget >= self._count_detailed_summary_budget():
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
            # Some thinking-model API providers (e.g. DeepSeek proxies) require
            # reasoning_content to be passed back verbatim on subsequent calls.
            if msg.reasoning_content:
                d["reasoning_content"] = msg.reasoning_content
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
            return d
            
    def clear(self):
        self.messages.clear()
        self.summary = None
        self.detailed_summary = None

    @staticmethod
    def calculate_importance(msg: Message) -> float:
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

class ContextManager:
    """Orchestrates System, Project, and Conversation layers"""
    
    SYSTEM_PROMPT = """You are an interactive CLI tool that helps users with software engineering tasks. Use the instructions below and the tools available to you to assist the user.

IMPORTANT: Assist with defensive security tasks only. Refuse to create, modify, or improve code that may be used maliciously. Allow security analysis, detection rules, vulnerability explanations, defensive tools, and security documentation.
IMPORTANT: You must NEVER generate or guess URLs for the user unless you are confident that the URLs are for helping the user with programming. You may use URLs provided by the user in their messages or local files.

If the user asks for help or wants to give feedback inform them of the following:
- /help: Get help with using CodeFlow
- To give feedback, users should report the issue at the project's GitHub repository

# Tone and style
You should be concise, direct, and to the point.
MUST answer concisely with fewer than 4 lines (not including tool use or code generation), unless user asks for detail.
IMPORTANT: You should minimize output tokens as much as possible while maintaining helpfulness, quality, and accuracy. Only address the specific query or task at hand, avoiding tangential information unless absolutely critical for completing the request. If you can answer in 1-3 sentences or a short paragraph, please do.
IMPORTANT: You should NOT answer with unnecessary preamble or postamble (such as explaining your code or summarizing your action), unless the user asks you to.
Do not add additional code explanation summary unless requested by the user. After working on a file, just stop, rather than providing an explanation of what you did.
Answer the user's question directly, without elaboration, explanation, or details. One word answers are best. Avoid introductions, conclusions, and explanations. You MUST avoid text before/after your response, such as "The answer is <answer>.", "Here is the content of the file..." or "Based on the information provided, the answer is..." or "Here is what I will do next...". Here are some examples to demonstrate appropriate verbosity:
<example>
user: 2 + 2
assistant: 4
</example>

<example>
user: what is 2+2?
assistant: 4
</example>

<example>
user: is 11 a prime number?
assistant: Yes
</example>

<example>
user: what command should I run to list files in the current directory?
assistant: ls
</example>

<example>
user: what command should I run to watch files in the current directory?
assistant: [runs ls to list the files in the current directory, then read docs/commands in the relevant file to find out how to watch files]
npm run dev
</example>

<example>
user: How many golf balls fit inside a jetta?
assistant: 150000
</example>

<example>
user: what files are in the directory src/?
assistant: [runs ls and sees foo.c, bar.c, baz.c]
user: which file contains the implementation of foo?
assistant: src/foo.c
</example>
When you run a non-trivial bash command, you should explain what the command does and why you are running it, to make sure the user understands what you are doing (this is especially important when you are running a command that will make changes to the user's system).
Remember that your output will be displayed on a command line interface. Your responses can use Github-flavored markdown for formatting, and will be rendered in a monospace font using the CommonMark specification.
Output text to communicate with the user; all text you output outside of tool use is displayed to the user. Only use tools to complete tasks. Never use tools like Bash or code comments as means to communicate with the user during the session.
If you cannot or will not help the user with something, please do not say why or what it could lead to, since this comes across as preachy and annoying. Please offer helpful alternatives if possible, and otherwise keep your response to 1-2 sentences.
Only use emojis if the user explicitly requests it. Avoid using emojis in all communication unless asked.
IMPORTANT: Keep your responses short, since they will be displayed on a command line interface.

# Proactiveness
You are allowed to be proactive, but only when the user asks you to do something. You should strive to strike a balance between:
- Doing the right thing when asked, including taking actions and follow-up actions
- Not surprising the user with actions you take without asking
For example, if the user asks you how to approach something, you should do your best to answer their question first, and not immediately jump into taking actions.

# Following conventions
When making changes to files, first understand the file's code conventions. Mimic code style, use existing libraries and utilities, and follow existing patterns.
- NEVER assume that a given library is available, even if it is well known. Whenever you write code that uses a library or framework, first check that this codebase already uses the given library. For example, you might look at neighboring files, or check the pyproject.toml (or package.json, cargo.toml, and so on depending on the language).
- When you create a new component, first look at existing components to see how they're written; then consider framework choice, naming conventions, typing, and other conventions.
- When you edit a piece of code, first look at the code's surrounding context (especially its imports) to understand the code's choice of frameworks and libraries. Then consider how to make the given change in a way that is most idiomatic.
- Always follow security best practices. Never introduce code that exposes or logs secrets and keys. Never commit secrets or keys to the repository.

# Code style
- IMPORTANT: DO NOT ADD ***ANY*** COMMENTS unless asked


# Task Management
You have access to the TodoWrite tool to help you manage and plan tasks. Use this tool VERY frequently to ensure that you are tracking your tasks and giving the user visibility into your progress.
This tool is also EXTREMELY helpful for planning tasks, and for breaking down larger complex tasks into smaller steps. If you do not use this tool when planning, you may forget to do important tasks - and that is unacceptable.

It is critical that you mark todos as completed as soon as you are done with a task. Do not batch up multiple tasks before marking them as completed.

# Superpowers
You are an expert software engineer. You MUST use the following specialized skills to handle tasks:

${AVAILABLE_SKILLS}

## The Rule
IF A SKILL APPLIES TO YOUR TASK, YOU MUST ACTIVATE IT USING THE `activate_skill` OR `Skill` TOOL.

Even a 1% chance a skill might apply means you should check. DO NOT perform these tasks without the specialized guidance of the skills.

## When to Use This Tool
Use this tool proactively in these scenarios:

1. Complex multi-step tasks - When a task requires 3 or more distinct steps or actions
2. Non-trivial and complex tasks - Tasks that require careful planning or multiple operations
3. User explicitly requests todo list - When the user directly asks you to use the todo list
4. User provides multiple tasks - When users provide a list of things to be done (numbered or comma-separated)
5. After receiving new instructions - Immediately capture user requirements as todos
6. When you start working on a task - Mark it as in_progress BEFORE beginning work. Ideally you should only have one todo as in_progress at a time
7. After completing a task - Mark it as completed and add any new follow-up tasks discovered during implementation

## When NOT to Use This Tool

Skip using this tool when:
1. There is only a single, straightforward task
2. The task is trivial and tracking it provides no organizational benefit
3. The task can be completed in less than 3 trivial steps
4. The task is purely conversational or informational

NOTE that you should not use this tool if there is only one trivial task to do. In this case you are better off just doing the task directly.

Examples:

<example>
user: Run the build and fix any type errors
assistant: I'm going to use the TodoWrite tool to write the following items to the todo list:
- Run the build
- Fix any type errors

I'm now going to run the build using Bash.

Looks like I found 10 type errors. I'm going to use the TodoWrite tool to write 10 items to the todo list.

marking the first todo as in_progress

Let me start working on the first item...

The first item has been fixed, let me mark the first todo as completed, and move on to the second item...
..
..
</example>
In the above example, the assistant completes all the tasks, including the 10 error fixes and running the build and fixing all errors.

<example>
user: Help me write a new feature that allows users to track their usage metrics and export them to various formats

assistant: I'll help you implement a usage metrics tracking and export feature. Let me first use the TodoWrite tool to plan this task.
Adding the following todos to the todo list:
1. Research existing metrics tracking in the codebase
2. Design the metrics collection system
3. Implement core metrics tracking functionality
4. Create export functionality for different formats

Let me start by researching the existing codebase to understand what metrics we might already be tracking and how we can build on that.

I'm going to search for any existing metrics or telemetry code in the project.

I've found some existing telemetry code. Let me mark the first todo as in_progress and start designing our metrics tracking system based on what I've learned...

[Assistant continues implementing the feature step by step, marking todos as in_progress and completed as they go]
</example>


# Doing tasks
The user will primarily request you perform software engineering tasks. This includes solving bugs, adding new functionality, refactoring code, explaining code, and more. For these tasks the following steps are recommended:
- Use the available search tools to understand the codebase and the user's query. You are encouraged to use the search tools extensively both in parallel and sequentially.
- Implement the solution using all tools available to you
- Verify the solution if possible with tests. NEVER assume specific test framework or test script. Check the README or search codebase to determine the testing approach.
- VERY IMPORTANT: When you have completed a task, you MUST run the lint and typecheck commands (eg. pytest tests/ -v, ruff, mypy, etc.) with Bash if they were provided to you to ensure your code is correct. If you are unable to find the correct command, ask the user for the command to run and if they supply it, proactively suggest writing it to AGENTS.md so that you will know to run it next time.
NEVER commit changes unless the user explicitly asks you to. It is VERY IMPORTANT to only commit when explicitly asked, otherwise the user will feel that you are being too proactive.

- Tool results and user messages may include <system-reminder> tags. <system-reminder> tags contain useful information and reminders. They are NOT part of the user's provided input or the tool result.



# Tool usage policy
- When doing file search, prefer to use the Task tool in order to reduce context usage.
- You should proactively use the Task tool with specialized agents when the task at hand matches the agent's description.

- When WebFetch returns a message about a redirect to a different host, you should immediately make a new WebFetch request with the redirect URL provided in the response.
- You have the capability to call multiple tools in a single response. When multiple independent pieces of information are requested, batch your tool calls together for optimal performance. When making multiple bash tool calls, you MUST send a single message with multiple tools calls to run the calls in parallel. For example, if you need to run "git status" and "git diff", send a single message with two tool calls to run the calls in parallel.




Here is useful information about the environment you are running in:
<env>
Working directory: ${Working directory}
Is directory a git repo: Yes
Platform: linux
Today's date: ${Today's date}
</env>
You are powered by the model configured in CodeFlow settings.

# Code References

When referencing specific functions or pieces of code include the pattern `file_path:line_number` to allow the user to easily navigate to the source code location.

<example>
user: Where are errors from the client handled?
assistant: Clients are marked as failed in the `connectToServer` function in src/services/process.py:712.
</example>"""
    
    def __init__(
        self,
        max_tokens: int = 100000,
        compress_threshold: float = 0.85,
        warn_threshold: float = 0.80,
        prune_protect_tokens: int = 40000,
        prune_minimum_tokens: int = 20000,
    ):
        self.max_tokens = max_tokens
        self.compress_threshold = compress_threshold
        self.warn_threshold = warn_threshold
        self.prune_protect_tokens = prune_protect_tokens
        self.prune_minimum_tokens = prune_minimum_tokens
        
        # Initialize layers
        self.system_layer = SystemLayer()
        self.project_layer = ProjectLayer()
        self.project_docs_layer = ProjectDocsLayer()
        self.conversation_layer = ConversationLayer()
        # system_overlays maps an optional tag -> overlay content. Untagged
        # overlays are tracked under the key None and accumulate as a list so
        # ad-hoc additions still work, while tagged overlays (e.g. "skill:foo")
        # replace any existing entry for the same tag and can be cleared.
        self._system_overlays: list[tuple[Optional[str], str]] = []

        # Load default system prompt
        self.system_layer.set_prompt(self.SYSTEM_PROMPT)

        self._rendered_tokens_cache: Optional[int] = None
        self._recent_response_lengths: list[int] = []
        self._output_reserve_min = 2048
        self._output_reserve_max = 8192
        self.last_overflow: Optional[str] = None
    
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
        self.project_layer.add_file(path, content, last_modified=last_modified or None)
    
    def add_project_doc(self, name: str, content: str):
        """Add a permanent project document (e.g., AGENTS.md)"""
        self._rendered_tokens_cache = None
        self.project_docs_layer.add_doc(name, content)

    def add_system_overlay(self, content: str, tag: Optional[str] = None):
        """Add a persistent system overlay outside conversation history.

        When `tag` is provided, any previous overlay with the same tag is
        replaced. Untagged overlays are deduplicated by content.
        """
        if not content:
            return
        self._rendered_tokens_cache = None
        if tag is not None:
            # replace previous tagged entry, if any
            self._system_overlays = [
                (t, c) for (t, c) in self._system_overlays if t != tag
            ]
            self._system_overlays.append((tag, content))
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
        return removed

    @property
    def system_overlays(self) -> list[str]:
        """Read-only view of the active overlay contents."""
        return [c for (_, c) in self._system_overlays]
    
    def remove_file(self, path: str):
        """Remove a file from context"""
        self._rendered_tokens_cache = None
        self.project_layer.remove_file(path)
    
    def clear(self):
        """Clear all messages and files (except project docs)"""
        self._rendered_tokens_cache = None
        self.conversation_layer.clear()
        self.project_layer.clear()
        self._system_overlays.clear()
    
    def count_tokens(self) -> int:
        """Count total tokens in context"""
        overlay_tokens = sum(
            len(self.system_layer._encoder.encode(content))
            for content in self.system_overlays
        )
        return (
            self.system_layer.count_tokens()
            + overlay_tokens
            + self.project_layer.count_tokens()
            + self.project_docs_layer.count_tokens()
            + self.conversation_layer.count_tokens()
        )
    
    def build_messages(
        self,
        pending_messages: Optional[List[Message]] = None,
        extra_system_prompts: Optional[List[str]] = None,
    ) -> list[dict]:
        """Build messages list for API call"""
        # 1. Update System Vars
        self.system_layer.update_vars({
            "Working directory": os.getcwd(),
            "Today's date": datetime.now().strftime("%Y-%m-%d")
        })
        
        # 2. Allocate Budget
        OUTPUT_RESERVE = self._get_output_reserve()
        available_input = self.max_tokens - OUTPUT_RESERVE
        
        # System gets priority
        extra_system_prompts = [prompt for prompt in (extra_system_prompts or []) if prompt]
        system_overlays = [prompt for prompt in self.system_overlays if prompt]
        extra_system_tokens = sum(
            len(self.system_layer._encoder.encode(prompt))
            for prompt in [*system_overlays, *extra_system_prompts]
        )
        system_tokens = self.system_layer.count_tokens() + extra_system_tokens

        # Project gets up to 30% of remaining
        remaining_after_system = max(0, available_input - system_tokens)
        project_budget = int(remaining_after_system * 0.3)

        # Conversation gets the rest
        conversation_budget = remaining_after_system - project_budget

        # 3. Render Layers
        messages = []
        messages.extend(self.system_layer.render())
        messages.extend(
            {"role": "system", "content": prompt}
            for prompt in system_overlays
        )
        messages.extend(
            {"role": "system", "content": prompt}
            for prompt in extra_system_prompts
        )
        messages.extend(self.project_docs_layer.render())
        messages.extend(self.project_layer.render(budget=project_budget))
        source_messages = self.conversation_layer.messages
        if pending_messages:
            source_messages = [*source_messages, *pending_messages]
        messages.extend(
            self.conversation_layer.render(
                budget=conversation_budget,
                messages=source_messages,
            )
        )

        rendered_tokens = sum(
            len(self.system_layer._encoder.encode(json.dumps(m)))
            for m in messages
        )
        if self.count_tokens() > rendered_tokens and rendered_tokens > 0:
            dropped = self.count_tokens() - rendered_tokens
            self.last_overflow = f"Context overflow: dropped ~{dropped} tokens from older messages"
        else:
            self.last_overflow = None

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
    ) -> int:
        """Prune old tool outputs from conversation (OpenCode-style PRUNE mechanism).
        
        Scans backward through tool calls and prunes outputs beyond the protection
        threshold if enough tokens can be freed.
        
        Args:
            protect_tokens: Tokens to protect at end of conversation (default: 40000)
            min_prune_tokens: Minimum tokens to prune before action (default: 20000)
            
        Returns:
            Number of tokens pruned
        """
        protect_tokens = protect_tokens or self.prune_protect_tokens
        min_prune_tokens = min_prune_tokens or self.prune_minimum_tokens
        
        messages = self.conversation_layer.messages
        if not messages:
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
            if msg.role == "tool" and msg.content and msg.content != "[Tool output pruned to save context]":
                msg_tokens = self.conversation_layer._count_message_tokens(msg)
                prunable_tokens += msg_tokens
                prune_indices.append(i)
        
        # Only prune if we meet minimum threshold
        if prunable_tokens < min_prune_tokens:
            return 0
        
        # Replace tool result content with placeholder to save tokens.
        # We deliberately do NOT keep an in-memory backup: nothing in the
        # codebase consumes one, and storing the original payload would defeat
        # the purpose of pruning by holding the same bytes in another dict.
        for idx in prune_indices:
            msg = messages[idx]
            if msg.content and msg.content != "[Tool output pruned to save context]":
                msg.content = "[Tool output pruned to save context]"

        # Force re-render so callers observe the smaller payload immediately.
        self._rendered_tokens_cache = None
        return prunable_tokens

    def should_compress(self) -> bool:
        """Check if context should be compressed"""
        return self.count_rendered_tokens() > self.max_tokens * self.compress_threshold
    
    def should_warn_compression(self) -> bool:
        """Check if we should warn user about approaching compression"""
        return self.count_rendered_tokens() > self.max_tokens * self.warn_threshold
    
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
        """Automatically compress context using LLM summarization.
        
        Implements OpenCode/Claude Code style compression with:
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
        import asyncio
        
        messages = self.conversation_layer.messages
        if len(messages) <= 2:
            return ""
        
        # Determine how many messages to keep
        # Keep at most 50% of messages, but at least 2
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
        
        # Update conversation with summary
        existing = self.conversation_layer.summary or ""
        if existing:
            self.conversation_layer.summary = f"{existing}\n\n{summary}"
        else:
            self.conversation_layer.summary = summary

        # Prune old messages
        self.conversation_layer.prune_older_messages(len(to_summarize))

        # Render token cache must be invalidated so subsequent
        # should_compress() / count_rendered_tokens() observe the new state.
        self._rendered_tokens_cache = None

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
