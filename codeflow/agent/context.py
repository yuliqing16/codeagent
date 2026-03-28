"""Context management for conversation history and files"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any, Tuple
import time
import os
from datetime import datetime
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
    last_accessed: float = 0.0
    
    def to_context_string(self) -> str:
        return f"--- {self.path} ---\n{self.content}\n--- end ---"


class ContextLayer(ABC):
    """Abstract base class for context layers"""
    
    def __init__(self):
        self._encoder = tiktoken.get_encoding("cl100k_base")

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
        # Simple substitution
        text = self.prompt
        for k, v in self.dynamic_vars.items():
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

    def add_file(self, path: str, content: str):
        self.files[path] = FileContext(
            path=path,
            content=content,
            last_modified=time.time(),
            last_accessed=time.time()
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


class ConversationLayer(ContextLayer):
    """Manages conversation history with summarization"""
    
    def __init__(self):
        super().__init__()
        self.messages: List[Message] = []
        self.summary: Optional[str] = None

    def add_message(self, message: Message):
        self.messages.append(message)

    def set_summary(self, summary: str):
        self.summary = summary

    def prune_older_messages(self, count: int):
        """Remove the first `count` messages"""
        if count > 0:
            self.messages = self.messages[count:]

    def count_tokens(self) -> int:
        total = 0
        if self.summary:
            total += len(self._encoder.encode(f"Previous conversation summary: {self.summary}"))
            
        for msg in self.messages:
            total += len(self._encoder.encode(msg.role))
            if msg.content:
                total += len(self._encoder.encode(msg.content))
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    total += len(self._encoder.encode(tc.name))
                    total += len(self._encoder.encode(tc.arguments))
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
        if self.summary:
            result.append({"role": "system", "content": f"Previous conversation summary: {self.summary}"})
        
        rendered_msgs: List[Dict] = []
        current_tokens = 0
        if self.summary:
            current_tokens += len(self._encoder.encode(result[0]["content"]))
            
        source_messages = self.messages if messages is None else messages

        for group in reversed(self._group_messages(source_messages)):
            msg_dicts = [self._msg_to_dict(msg) for msg in group]
            msg_tokens = sum(
                len(self._encoder.encode(str(msg_dict)))
                for msg_dict in msg_dicts
            )
            
            if budget is not None and current_tokens + msg_tokens > budget:
                break

            rendered_msgs = msg_dicts + rendered_msgs
            current_tokens += msg_tokens
            
        return result + rendered_msgs

    def _msg_to_dict(self, msg: Message) -> Dict:
        if msg.role == "assistant" and msg.tool_calls:
            return {
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": tc.type,
                        "function": {"name": tc.name, "arguments": tc.arguments}
                    } for tc in msg.tool_calls
                ]
            }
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
You MUST answer concisely with fewer than 4 lines (not including tool use or code generation), unless user asks for detail.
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
    
    def __init__(self, max_tokens: int = 100000):
        self.max_tokens = max_tokens
        
        # Initialize layers
        self.system_layer = SystemLayer()
        self.project_layer = ProjectLayer()
        self.conversation_layer = ConversationLayer()
        
        # Load default system prompt
        self.system_layer.set_prompt(self.SYSTEM_PROMPT)
    
    def add_message(
        self,
        role: str,
        content: Optional[str] = None,
        tool_calls: Optional[list[ToolCall]] = None,
        tool_call_id: Optional[str] = None
    ):
        """Add a message to the conversation"""
        self.conversation_layer.add_message(Message(
            role=role,
            content=content,
            tool_calls=tool_calls,
            tool_call_id=tool_call_id
        ))
    
    def add_file(self, path: str, content: str, last_modified: float = 0.0):
        """Add a file to the context"""
        self.project_layer.add_file(path, content)
    
    def remove_file(self, path: str):
        """Remove a file from context"""
        self.project_layer.remove_file(path)
    
    def clear(self):
        """Clear all messages and files"""
        self.conversation_layer.clear()
        self.project_layer.clear()
    
    def count_tokens(self) -> int:
        """Count total tokens in context"""
        return (self.system_layer.count_tokens() + 
                self.project_layer.count_tokens() + 
                self.conversation_layer.count_tokens())
    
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
        # Reserve output tokens (approx 4k)
        OUTPUT_RESERVE = 4096
        available_input = self.max_tokens - OUTPUT_RESERVE
        
        # System gets priority
        extra_system_prompts = [prompt for prompt in (extra_system_prompts or []) if prompt]
        extra_system_tokens = sum(
            len(self.system_layer._encoder.encode(prompt))
            for prompt in extra_system_prompts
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
            for prompt in extra_system_prompts
        )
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
        
        return messages

    def count_rendered_tokens(
        self,
        pending_messages: Optional[List[Message]] = None,
        extra_system_prompts: Optional[List[str]] = None,
    ) -> int:
        """Count tokens for the exact payload that would be sent to the model."""
        messages = self.build_messages(
            pending_messages=pending_messages,
            extra_system_prompts=extra_system_prompts,
        )
        return sum(
            len(self.system_layer._encoder.encode(str(message)))
            for message in messages
        )
    
    def should_compress(self) -> bool:
        """Check if context should be compressed"""
        return self.count_tokens() > self.max_tokens * 0.9
    
    def compress(self, summary: str):
        """Compress old messages into a summary"""
        self.conversation_layer.set_summary(summary)
        # Prune old messages
        # Simple heuristic: clear all but last 10 messages
        msg_count = len(self.conversation_layer.messages)
        if msg_count > 10:
            self.conversation_layer.prune_older_messages(msg_count - 10)
    
    # Delegate messages property for compatibility with tests
    @property
    def messages(self) -> List[Message]:
        return self.conversation_layer.messages

    # Delegate files property for compatibility with tests
    @property
    def files(self) -> Dict[str, FileContext]:
        return self.project_layer.files
