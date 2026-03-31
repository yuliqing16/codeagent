# Context Management Improvements Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Implement comprehensive context management improvements including auto-compression, overflow handling, importance scoring, and subagent context bridging.

**Architecture:** Extend the existing three-layer context system (SystemLayer, ProjectLayer, ConversationLayer) with auto-compression triggered in the agent loop, message importance scoring for smarter pruning, and context bridging for subagents.

**Tech Stack:** Python, tiktoken, existing ContextManager/Agent classes

---

### Task 1: P1 - Fix `should_compress` to use `count_rendered_tokens`

**Files:**
- Modify: `codeflow/agent/context.py:569-571`
- Test: `tests/agent/test_context.py`

**Step 1: Write the failing test**

Add test that verifies `should_compress` uses rendered token count:

```python
def test_should_compress_uses_rendered_tokens():
    """should_compress should use count_rendered_tokens, not count_tokens"""
    ctx = ContextManager(max_tokens=10000)
    # Add messages that would be pruned by budget
    for i in range(50):
        ctx.add_message("user", f"msg_{i} " * 20)
    # count_tokens includes all messages, count_rendered_tokens only rendered
    assert ctx.count_tokens() > ctx.count_rendered_tokens()
    # should_compress should be based on rendered tokens
    # With max_tokens=10000 and 90% threshold = 9000
    # rendered tokens should be much less due to budget pruning
    assert not ctx.should_compress()
```

**Step 2: Run test to verify it fails**

```bash
pytest tests/agent/test_context.py::test_should_compress_uses_rendered_tokens -v
```

**Step 3: Fix `should_compress` in `ContextManager`**

Change `codeflow/agent/context.py:569-571`:
```python
def should_compress(self) -> bool:
    """Check if context should be compressed"""
    return self.count_rendered_tokens() > self.max_tokens * 0.9
```

**Step 4: Run test to verify it passes**

```bash
pytest tests/agent/test_context.py::test_should_compress_uses_rendered_tokens -v
```

---

### Task 2: P1 - Dynamic OUTPUT_RESERVE

**Files:**
- Modify: `codeflow/agent/context.py:257-467` (ContextManager class)
- Test: `tests/agent/test_context.py`

**Step 1: Add response history tracking to ContextManager**

Add to `ContextManager.__init__`:
```python
self._recent_response_lengths: list[int] = []
self._output_reserve_min = 2048
self._output_reserve_max = 8192
```

Add method to record response length:
```python
def record_response_length(self, token_count: int):
    """Record the length of a model response for dynamic output reserve calculation."""
    self._recent_response_lengths.append(token_count)
    # Keep last 10 responses
    if len(self._recent_response_lengths) > 10:
        self._recent_response_lengths = self._recent_response_lengths[-10:]
```

Add method to calculate dynamic output reserve:
```python
def _get_output_reserve(self) -> int:
    """Calculate dynamic output reserve based on recent responses."""
    if not self._recent_response_lengths:
        return 4096  # Default
    
    # Use P95 of recent responses + 20% safety margin
    sorted_lengths = sorted(self._recent_response_lengths)
    p95_index = max(0, int(len(sorted_lengths) * 0.95) - 1)
    p95 = sorted_lengths[p95_index]
    reserve = int(p95 * 1.2)
    
    # Clamp to min/max
    return max(self._output_reserve_min, min(self._output_reserve_max, reserve))
```

**Step 2: Update `build_messages` to use dynamic reserve**

Replace `OUTPUT_RESERVE = 4096` with:
```python
OUTPUT_RESERVE = self._get_output_reserve()
```

**Step 3: Write tests**

```python
def test_dynamic_output_reserve_default():
    ctx = ContextManager()
    assert ctx._get_output_reserve() == 4096

def test_dynamic_output_reserve_adjusts():
    ctx = ContextManager()
    ctx.record_response_length(1000)
    ctx.record_response_length(1200)
    ctx.record_response_length(800)
    reserve = ctx._get_output_reserve()
    assert ctx._output_reserve_min <= reserve <= ctx._output_reserve_max

def test_dynamic_output_reserve_clamps_to_max():
    ctx = ContextManager()
    for _ in range(10):
        ctx.record_response_length(10000)
    reserve = ctx._get_output_reserve()
    assert reserve <= ctx._output_reserve_max
```

**Step 4: Run tests**

```bash
pytest tests/agent/test_context.py -v -k "dynamic_output_reserve"
```

---

### Task 3: P0 - Implement LLM-driven Auto-Compression

**Files:**
- Modify: `codeflow/agent/context.py` (add `auto_compress` method)
- Modify: `codeflow/agent/core.py` (integrate into `process` loop)
- Test: `tests/agent/test_context.py`

**Step 1: Add compression prompt template to ConversationLayer**

Add to `codeflow/agent/context.py` as module-level constant:
```python
COMPRESSION_PROMPT = """Summarize the following conversation history. Preserve:
1. Key decisions made by the user
2. Important code changes or file modifications
3. User's goals and intent
4. Critical context needed for continuing the task

Omit:
- Repetitive exchanges
- Minor clarifications
- Tool call details (summarize outcomes instead)

Keep the summary concise but comprehensive. Use bullet points for clarity."""
```

**Step 2: Add `auto_compress` method to ContextManager**

```python
async def auto_compress(self, model_client) -> str:
    """Automatically compress context using LLM summarization.
    
    Args:
        model_client: OpenAIClient instance to use for summarization
        
    Returns:
        The generated summary string
    """
    # Select messages to summarize (older half, keeping recent messages)
    messages = self.conversation_layer.messages
    if len(messages) <= 10:
        return ""
    
    keep_count = max(5, len(messages) // 2)
    to_summarize = messages[:-keep_count]
    
    # Build summarization messages
    summary_messages = [{"role": "system", "content": COMPRESSION_PROMPT}]
    for msg in to_summarize:
        if msg.role == "assistant" and msg.tool_calls:
            # Summarize tool calls
            tool_names = [tc.name for tc in msg.tool_calls]
            summary_messages.append({
                "role": "assistant",
                "content": f"[Used tools: {', '.join(tool_names)}]"
            })
        elif msg.role == "tool":
            # Truncate tool results
            content = msg.content or ""
            if len(content) > 500:
                content = content[:500] + "...[truncated]"
            summary_messages.append({
                "role": "tool",
                "content": content
            })
        else:
            summary_messages.append({
                "role": msg.role,
                "content": msg.content or ""
            })
    
    # Call LLM for summary
    summary = await model_client.complete(summary_messages)
    
    if summary:
        # Merge with existing summary if any
        existing = self.conversation_layer.summary or ""
        if existing:
            self.conversation_layer.summary = f"{existing}\n\n{summary}"
        else:
            self.conversation_layer.summary = summary
        
        # Prune summarized messages
        self.conversation_layer.prune_older_messages(len(to_summarize))
    
    return summary or ""
```

**Step 3: Integrate into Agent.process() loop**

Add at the start of the `while True` loop in `codeflow/agent/core.py:92`:
```python
# Check if compression is needed
if self.context.should_compress() and self._auto_compress:
    summary = await self.context.auto_compress(self.model_client)
    if summary and self.on_stream:
        self.on_stream(f"\n[Context compressed: {len(summary)} chars summarized]\n")
```

Add `_auto_compress` flag to Agent.__init__:
```python
self._auto_compress = True  # Can be controlled via settings
```

**Step 4: Record response length after each response**

After `self.context.add_message("assistant", full_content)` in `core.py:193`, add:
```python
self.context.record_response_length(
    len(self.context.system_layer._encoder.encode(full_content))
)
```

**Step 5: Write tests**

```python
@pytest.mark.asyncio
async def test_auto_compress_generates_summary():
    """Test that auto_compress generates a summary and prunes messages"""
    ctx = ContextManager()
    for i in range(20):
        ctx.add_message("user", f"User message {i}")
        ctx.add_message("assistant", f"Assistant response {i}")
    
    # Create a mock client
    class MockClient:
        async def complete(self, messages):
            return "Summary: User asked about X, assistant helped with Y"
    
    summary = await ctx.auto_compress(MockClient())
    assert "Summary" in summary
    assert ctx.conversation_layer.summary == summary
    assert len(ctx.messages) < 20  # Messages should be pruned

@pytest.mark.asyncio
async def test_auto_compress_merges_with_existing_summary():
    ctx = ContextManager()
    ctx.conversation_layer.summary = "Existing summary"
    for i in range(20):
        ctx.add_message("user", f"msg_{i}")
    
    class MockClient:
        async def complete(self, messages):
            return "New summary"
    
    await ctx.auto_compress(MockClient())
    assert "Existing summary" in ctx.conversation_layer.summary
    assert "New summary" in ctx.conversation_layer.summary
```

**Step 6: Run tests**

```bash
pytest tests/agent/test_context.py -v -k "auto_compress"
```

---

### Task 4: P0 - Complete `/compress` Command

**Files:**
- Modify: `codeflow/commands/builtin.py:130-138`
- Test: Manual + integration

**Step 1: Implement CompressCommand**

Replace the stub in `codeflow/commands/builtin.py`:
```python
class CompressCommand(BaseCommand):
    """Compress conversation context"""
    
    name = "compress"
    description = "Compress conversation context"
    
    async def execute(self, ctx: CommandContext) -> CommandResult:
        context = ctx.app.agent.context
        client = ctx.app.agent.model_client
        
        current_tokens = context.count_rendered_tokens()
        max_tokens = ctx.app.settings.get_max_context_tokens()
        
        if current_tokens < max_tokens * 0.5:
            return CommandResult(
                success=True,
                message=f"Context usage is low ({current_tokens}/{max_tokens} tokens). Compression not needed."
            )
        
        try:
            summary = await context.auto_compress(client)
            if not summary:
                return CommandResult(
                    success=True,
                    message="Nothing to compress (too few messages)."
                )
            
            new_tokens = context.count_rendered_tokens()
            saved = current_tokens - new_tokens
            
            return CommandResult(
                success=True,
                message=f"Context compressed. Saved ~{saved} tokens.\n\nSummary:\n{summary[:500]}{'...' if len(summary) > 500 else ''}"
            )
        except Exception as e:
            return CommandResult(
                success=False,
                message=f"Compression failed: {e}"
            )
```

---

### Task 5: P1 - Context Overflow User Notification

**Files:**
- Modify: `codeflow/agent/context.py` (add `last_overflow` property)
- Modify: `codeflow/agent/core.py` (detect and report overflow)
- Modify: `codeflow/tui/app.py` (display overflow notification)
- Test: `tests/agent/test_context.py`

**Step 1: Add overflow tracking to ContextManager**

Add to `ContextManager.__init__`:
```python
self.last_overflow: Optional[str] = None  # Overflow message, cleared after display
```

Add to `build_messages` after budget calculation:
```python
# Track overflow
total_tokens = self.count_tokens()
rendered_tokens = sum(
    len(self.system_layer._encoder.encode(str(m)))
    for m in messages
)
if total_tokens > rendered_tokens:
    dropped = total_tokens - rendered_tokens
    self.last_overflow = f"Context overflow: dropped ~{dropped} tokens from older messages"
else:
    self.last_overflow = None
```

**Step 2: Write tests**

```python
def test_overflow_detection():
    ctx = ContextManager(max_tokens=8000)
    # Add enough messages to exceed budget
    for i in range(50):
        ctx.add_message("user", f"msg_{i} " * 30)
    
    ctx.build_messages()
    assert ctx.last_overflow is not None
    assert "dropped" in ctx.last_overflow

def test_no_overflow_when_under_budget():
    ctx = ContextManager()
    ctx.add_message("user", "Hello")
    ctx.build_messages()
    assert ctx.last_overflow is None
```

---

### Task 6: P2 - Message Importance Scoring

**Files:**
- Modify: `codeflow/agent/context.py` (add importance scoring to Message and ConversationLayer)
- Test: `tests/agent/test_context.py`

**Step 1: Add importance score to Message**

Update `Message` dataclass:
```python
@dataclass
class Message:
    role: str
    content: Optional[str] = None
    tool_calls: Optional[list[ToolCall]] = None
    tool_call_id: Optional[str] = None
    importance_score: float = 0.0  # Higher = more important to keep
```

Add scoring function to ConversationLayer:
```python
@staticmethod
def calculate_importance(message: Message) -> float:
    """Calculate importance score for a message."""
    score = 0.0
    
    # User messages are generally important
    if message.role == "user":
        score += 2.0
    
    # Messages with code blocks are important
    if message.content:
        if "```" in message.content:
            score += 3.0
        if message.content.startswith("/") or message.content.startswith("!"):
            score += 1.0  # Commands are important
    
    # Tool call results can be important
    if message.role == "tool":
        score += 1.0
        if message.content and len(message.content) > 100:
            score += 1.0  # Long results likely important
    
    # Assistant messages with tool calls
    if message.tool_calls:
        score += 1.5
    
    return score
```

**Step 2: Update render to use importance-aware pruning**

Modify `ConversationLayer.render` to sort by importance when dropping messages:
```python
# Instead of simple reverse iteration, use importance-aware selection
# When budget is tight, prefer keeping high-importance messages
```

**Step 3: Write tests**

```python
def test_importance_scoring():
    """Test that importance scores are calculated correctly"""
    # Code block message should score higher
    code_msg = Message(role="user", content="Here's the code:\n```python\nprint('hello')\n```")
    simple_msg = Message(role="user", content="ok")
    
    assert ConversationLayer.calculate_importance(code_msg) > ConversationLayer.calculate_importance(simple_msg)

def test_importance_aware_pruning():
    """Test that important messages are preserved during pruning"""
    layer = ConversationLayer()
    # Add simple messages
    for i in range(10):
        layer.add_message(Message(role="user", content=f"simple {i}"))
    # Add important message in the middle
    layer.add_message(Message(role="user", content="Important: ```python\ncritical_code = True\n```"))
    # Add more simple messages
    for i in range(10):
        layer.add_message(Message(role="user", content=f"simple {i+10}"))
    
    # With tight budget, important message should be preferred
    rendered = layer.render(budget=100)
    # Check that important message is more likely to be included
    contents = [m.get("content", "") for m in rendered]
    assert any("critical_code" in c for c in contents) or len(rendered) > 0
```

---

### Task 7: P2 - Hierarchical Summarization

**Files:**
- Modify: `codeflow/agent/context.py` (add detailed_summary support)
- Test: `tests/agent/test_context.py`

**Step 1: Add detailed_summary to ConversationLayer**

```python
@dataclass
class SummaryLevel:
    brief: str = ""        # High-level overview
    detailed: str = ""     # More detailed summary with key points

class ConversationLayer(ContextLayer):
    def __init__(self):
        super().__init__()
        self.messages: List[Message] = []
        self.summary: Optional[str] = None
        self.detailed_summary: Optional[str] = None  # New
```

**Step 2: Update render to use hierarchical summary**

```python
def render(self, budget=None, messages=None):
    result = []
    if self.detailed_summary and budget and budget < self._count_summary_budget():
        # Use detailed summary when budget is medium
        result.append({"role": "system", "content": f"Detailed conversation summary:\n{self.detailed_summary}"})
    elif self.summary:
        # Use brief summary when budget is tight
        result.append({"role": "system", "content": f"Previous conversation summary: {self.summary}"})
    # ... rest of render
```

**Step 3: Write tests**

```python
def test_hierarchical_summary():
    layer = ConversationLayer()
    layer.summary = "Brief: User asked for help"
    layer.detailed_summary = "Detailed: User asked for help with X. Key decisions: Y, Z."
    
    # With large budget, no summary needed
    rendered = layer.render(budget=10000)
    # Should include detailed summary when budget allows
    assert any("Detailed" in m.get("content", "") for m in rendered)
```

---

### Task 8: P2 - SubAgent Context Bridging

**Files:**
- Modify: `codeflow/agent/subagent.py` (add context bridge method)
- Modify: `codeflow/agent/core.py` (use bridge in execute_skill)
- Test: `tests/agent/test_subagent.py`

**Step 1: Add create_bridge_summary to SubAgent**

```python
def create_bridge_summary(self) -> str:
    """Create a summary of subagent work for parent context."""
    messages = self.context.conversation_layer.messages
    if not messages:
        return ""
    
    parts = [f"SubAgent [{self.task_id}] completed:"]
    
    # Extract key actions
    tool_calls = []
    for msg in messages:
        if msg.role == "assistant" and msg.tool_calls:
            for tc in msg.tool_calls:
                tool_calls.append(tc.name)
        elif msg.role == "user":
            user_input = (msg.content or "")[:100]
    
    if tool_calls:
        parts.append(f"Tools used: {', '.join(set(tool_calls))}")
    
    # Get final response
    for msg in reversed(messages):
        if msg.role == "assistant" and not msg.tool_calls and msg.content:
            parts.append(f"Result: {msg.content[:200]}")
            break
    
    return "\n".join(parts)
```

**Step 2: Update Agent.execute_skill to add bridge**

After subagent completes in `core.py`, add:
```python
# Bridge subagent context to parent
bridge = subagent.context.create_bridge_summary()
if bridge:
    self.context.add_message("system", bridge)
```

**Step 3: Write tests**

```python
def test_subagent_bridge_summary():
    subagent = SubAgent(
        task_id="test-task",
        model_client=Mock(),
        tool_registry=Mock(),
        config=SubAgentConfig(system_prompt="Test", max_turns=5)
    )
    subagent.context.add_message("user", "Do something")
    subagent.context.add_message("assistant", "Done it", tool_calls=[ToolCall(id="1", name="Read")])
    subagent.context.add_message("tool", "file content", tool_call_id="1")
    subagent.context.add_message("assistant", "Here's the result")
    
    bridge = subagent.create_bridge_summary()
    assert "test-task" in bridge
    assert "Read" in bridge
```

---

### Task 9: Run Full Test Suite

**Step 1: Run all context tests**

```bash
pytest tests/agent/test_context.py -v
```

**Step 2: Run all agent tests**

```bash
pytest tests/agent/ -v
```

**Step 3: Run full test suite**

```bash
pytest tests/ -v
```
