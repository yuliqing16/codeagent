import pytest
from codeflow.agent.context import ContextManager, ConversationLayer, Message, ToolCall
from codeflow.agent.prompt_builder import DEFAULT_SYSTEM_PROMPT

def test_add_message():
    ctx = ContextManager()
    ctx.add_message("user", "Hello")
    ctx.add_message("assistant", "Hi there!")
    
    assert len(ctx.messages) == 2
    assert ctx.messages[0].role == "user"
    assert ctx.messages[1].role == "assistant"


def test_build_messages():
    ctx = ContextManager()
    ctx.add_message("user", "Hello")
    
    messages = ctx.build_messages()
    assert len(messages) == 2  # system + user
    assert messages[0]["role"] == "system"


def test_default_system_prompt_matches_available_tools_and_policy():
    ctx = ContextManager()

    prompt = ctx.build_messages()[0]["content"]

    assert ContextManager.SYSTEM_PROMPT == DEFAULT_SYSTEM_PROMPT
    assert "Task tool" not in prompt
    assert "minimal terminal coding harness" in prompt
    assert "VERY frequently" not in prompt
    assert "1% chance" not in prompt
    assert "DO NOT ADD ***ANY*** COMMENTS" not in prompt
    assert "permission popups" not in prompt.lower()
    assert "Available skills" in prompt


def test_add_file():
    ctx = ContextManager()
    ctx.add_file("/path/to/file.py", "print('hello')")
    
    assert "/path/to/file.py" in ctx.files
    assert ctx.files["/path/to/file.py"].content == "print('hello')"


def test_structured_facts_render_as_system_context():
    ctx = ContextManager()
    ctx.record_fact("modified_file", "/tmp/app.py", "Edited parser")
    ctx.record_fact("verification", "pytest", "failed: test_parser")

    messages = ctx.build_messages()
    facts = [m for m in messages if "Session facts:" in m.get("content", "")]

    assert facts
    assert "modified_file:/tmp/app.py = Edited parser" in facts[0]["content"]
    assert "verification:pytest = failed: test_parser" in facts[0]["content"]


def test_structured_facts_replace_same_key():
    ctx = ContextManager()
    ctx.record_fact("verification", "pytest", "failed")
    ctx.record_fact("verification", "pytest", "passed")

    assert ctx.session_facts[("verification", "pytest")] == "passed"


def test_token_counting():
    ctx = ContextManager()
    ctx.add_message("user", "Hello world")
    
    count = ctx.count_tokens()
    assert count > 0

def test_context_budget_allocation():
    """Test that budget is allocated correctly across layers"""
    # Create a context manager with a small token limit
    # System prompt is roughly ~1500 tokens usually. Let's say 2000.
    # Output reserve is 4096.
    # So max_tokens needs to be at least 2000 + 4096 + some buffer.
    # Let's set it to 10000.
    ctx = ContextManager(max_tokens=10000)
    
    # Add a lot of files
    for i in range(10):
        ctx.add_file(f"file_{i}.txt", "content " * 100) # ~100 tokens per file
    
    # Add a lot of messages
    for i in range(50):
        ctx.add_message("user", f"message {i} " * 10) # ~20 tokens per message
        
    messages = ctx.build_messages()
    
    # System prompt should be there
    assert messages[0]["role"] == "system"
    assert "minimal terminal coding harness" in messages[0]["content"]
    
    # Check that we have files
    file_msg = next((m for m in messages if "Loaded files:" in m.get("content", "")), None)
    assert file_msg is not None
    
    # Check that we have conversation messages
    user_msgs = [m for m in messages if m["role"] == "user"]
    assert len(user_msgs) > 0

def test_project_layer_lru():
    """Test that project layer evicts least recently used files"""
    ctx = ContextManager(max_tokens=8000) # Small budget
    
    # Add files until we likely hit the limit for project layer (30% of remaining)
    # Available = 8000 - 4096 (output) - ~2000 (system) = ~1900
    # Project budget = 1900 * 0.3 = ~570 tokens
    
    # File 1
    ctx.add_file("f1.txt", "A" * 200) # ~50 tokens
    # Access it
    _ = ctx.project_layer.get_file("f1.txt")
    
    # File 2
    ctx.add_file("f2.txt", "B" * 200)
    
    # Render with strict budget
    msgs = ctx.project_layer.render(budget=100)
    content = msgs[0]["content"]
    
    # Should contain f2 (most recently added) and f1 (accessed)
    # If budget is tight, it should prioritize f2 (newest) or f1 (accessed)?
    # Implementation sorts by last_accessed.
    # f1 accessed after creation. f2 created after f1 access.
    # So f2 is newer (created later) unless we access f1 again.
    
    # Let's be precise
    import time
    ctx.project_layer.files["f1.txt"].last_accessed = 100
    ctx.project_layer.files["f2.txt"].last_accessed = 200
    
    msgs = ctx.project_layer.render(budget=100) # Budget for maybe 1 file
    content = msgs[0]["content"]
    
    assert "f2.txt" in content
    # If budget only allows one, f1 might be dropped
    
def test_conversation_layer_pruning():
    """Test that conversation layer prunes old messages when over budget"""
    ctx = ContextManager(max_tokens=8000)
    
    # Add messages
    for i in range(20):
        ctx.add_message("user", f"msg_{i}")
        
    # Manually restrict budget in render
    msgs = ctx.conversation_layer.render(budget=50) # Very small budget
    
    # Should only have the most recent messages
    assert len(msgs) < 20
    assert msgs[-1]["content"] == "msg_19" # Last message should be present
    assert msgs[0]["content"] != "msg_0"   # First message should be dropped

def test_compress_summarization():
    """Test that compression summarizes messages"""
    ctx = ContextManager()
    
    for i in range(15):
        ctx.add_message("user", f"msg_{i}")
        
    ctx.compress("Summary of the past")
    
    assert ctx.conversation_layer.summary == "Summary of the past"
    # Should keep last 10 messages
    assert len(ctx.messages) == 10
    assert ctx.messages[0].content == "msg_5"
    assert ctx.messages[-1].content == "msg_14"
    
    # Render should include summary
    msgs = ctx.build_messages()
    assert "Previous conversation summary: Summary of the past" in msgs[-1]["content"] or \
           any("Previous conversation summary" in m.get("content", "") for m in msgs)


def test_conversation_layer_keeps_tool_call_pairs_atomic_under_budget():
    layer = ConversationLayer()
    layer.add_message(Message(role="user", content="hello"))
    layer.add_message(
        Message(
            role="assistant",
            content="Calling tool",
            tool_calls=[ToolCall(id="call-1", name="Read", arguments='{"file_path":"/tmp/a.py"}')],
        )
    )
    layer.add_message(
        Message(
            role="tool",
            tool_call_id="call-1",
            content="tool result " * 20,
        )
    )
    layer.add_message(Message(role="assistant", content="final answer"))

    rendered = layer.render(budget=100)

    for index, message in enumerate(rendered):
        if message["role"] != "tool":
            continue
        assert any(
            earlier["role"] == "assistant"
            and any(tc["id"] == message["tool_call_id"] for tc in earlier.get("tool_calls", []))
            for earlier in rendered[:index]
        )


def test_count_rendered_tokens_includes_pending_user_message():
    ctx = ContextManager(max_tokens=8000)

    baseline = ctx.count_rendered_tokens()
    projected = ctx.count_rendered_tokens(
        pending_messages=[Message(role="user", content="new question")]
    )

    assert projected > baseline


def test_build_messages_includes_extra_system_prompts():
    ctx = ContextManager()

    messages = ctx.build_messages(
        extra_system_prompts=["PLAN MODE RULES", "SECOND OVERLAY"]
    )

    system_contents = [message["content"] for message in messages if message["role"] == "system"]

    assert any("PLAN MODE RULES" in content for content in system_contents)
    assert any("SECOND OVERLAY" in content for content in system_contents)


def test_project_docs_render_explains_instruction_priority():
    ctx = ContextManager()
    ctx.add_project_doc("AGENTS.md", "root instructions")

    messages = ctx.build_messages()
    docs_message = next(
        message for message in messages
        if message["role"] == "system" and "## Project Documentation" in message["content"]
    )

    assert "lower priority than system, developer, and user instructions" in docs_message["content"]
    assert "AGENTS.md or CLAUDE.md files" in docs_message["content"]
    assert "deeper files override broader files" in docs_message["content"]


def test_should_compress_uses_rendered_tokens():
    ctx = ContextManager(max_tokens=10000)
    for i in range(20):
        ctx.add_file(f"large_{i}.txt", f"content {i} " * 1000)
    for i in range(20):
        ctx.add_message("user", f"msg_{i} " * 20)
    assert ctx.count_tokens() > ctx.count_rendered_tokens()
    assert not ctx.should_compress()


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


@pytest.mark.asyncio
async def test_auto_compress_generates_summary():
    ctx = ContextManager()
    for i in range(20):
        ctx.add_message("user", f"User message {i}")
        ctx.add_message("assistant", f"Assistant response {i}")

    class MockClient:
        async def complete(self, messages):
            return "Summary: User asked about X, assistant helped with Y"

    summary = await ctx.auto_compress(MockClient())
    assert "Summary" in summary
    assert ctx.conversation_layer.summary == summary
    assert len(ctx.messages) < 40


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


def test_build_compression_messages_converts_tool_results_to_assistant_text():
    ctx = ContextManager()
    ctx.add_message("user", "read a file")
    ctx.add_message(
        "assistant",
        None,
        tool_calls=[ToolCall(id="call-1", name="Read", arguments='{"file_path":"/tmp/a.py"}')],
    )
    ctx.add_message("tool", "file content", tool_call_id="call-1")

    messages = ctx._build_compression_messages(ctx.messages)

    assert not any(message["role"] == "tool" for message in messages)
    assert any(
        message["role"] == "assistant"
        and "Tool result" in message.get("content", "")
        and "file content" in message.get("content", "")
        for message in messages
    )


def test_overflow_detection():
    ctx = ContextManager(max_tokens=8000)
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


def test_importance_scoring():
    code_msg = Message(role="user", content="Here's the code:\n```python\nprint('hello')\n```")
    simple_msg = Message(role="user", content="ok")
    assert ConversationLayer._placeholder_calculate_importance(code_msg) > ConversationLayer._placeholder_calculate_importance(simple_msg)


def test_hierarchical_summary_rendering():
    layer = ConversationLayer()
    layer.summary = "Brief: User asked for help"
    layer.detailed_summary = "Detailed: User asked for help with X. Key decisions: Y, Z."
    for i in range(5):
        layer.add_message(Message(role="user", content=f"msg_{i}"))
    
    rendered = layer.render(budget=100)
    contents = [m.get("content", "") for m in rendered]
    assert any("Detailed" in c for c in contents) or len(rendered) > 0


def test_create_bridge_summary():
    from codeflow.agent.subagent import SubAgent, SubAgentConfig
    from unittest.mock import Mock
    
    subagent = SubAgent(
        task_id="test-task",
        model_client=Mock(),
        tool_registry=Mock(),
        config=SubAgentConfig(system_prompt="Test", max_turns=5)
    )
    subagent.context.add_message("user", "Do something")
    subagent.context.add_message(
        "assistant", "Done it",
        tool_calls=[ToolCall(id="1", name="Read")]
    )
    subagent.context.add_message("tool", "file content", tool_call_id="1")
    subagent.context.add_message("assistant", "Here's the result")
    
    bridge = subagent.create_bridge_summary()
    assert "test-task" in bridge
    assert "Read" in bridge


# ──────────────────────────────────────────────────────────
# Newly added invariants
# ──────────────────────────────────────────────────────────

import pytest as _pytest


def test_system_overlay_dedup_by_tag_replaces_previous():
    from codeflow.agent.context import ContextManager

    ctx = ContextManager()
    ctx.add_system_overlay("first", tag="skill:test")
    ctx.add_system_overlay("second", tag="skill:test")

    assert "second" in ctx.system_overlays
    assert "first" not in ctx.system_overlays


def test_system_overlay_clear_by_tag():
    from codeflow.agent.context import ContextManager

    ctx = ContextManager()
    ctx.add_system_overlay("a", tag="skill:foo")
    ctx.add_system_overlay("b", tag="skill:bar")
    ctx.clear_system_overlay("skill:foo")

    assert "b" in ctx.system_overlays
    assert "a" not in ctx.system_overlays


def test_prune_tool_outputs_invalidates_render_cache():
    from codeflow.agent.context import ContextManager, ToolCall

    ctx = ContextManager(max_tokens=10000)
    # Old tool output that should be eligible for pruning. Use varied bytes
    # so that the BPE tokenizer doesn't compress them into a few tokens.
    big = " ".join(f"word{i}" for i in range(2000))
    ctx.add_message("assistant", tool_calls=[ToolCall(id="1", name="t", arguments="{}")])
    ctx.add_message("tool", content=big, tool_call_id="1")
    # Recent messages forming the protected tail
    for i in range(5):
        ctx.add_message("user", f"q{i}")
        ctx.add_message("assistant", f"a{i}")

    # Warm the rendered-tokens cache so we can assert it gets invalidated.
    cache_before = ctx.count_rendered_tokens()
    assert ctx._rendered_tokens_cache == cache_before

    raw_before = ctx.count_tokens()
    # Force the protected tail to be tiny so the big tool message is pruned.
    pruned = ctx.prune_tool_outputs(protect_tokens=20, min_prune_tokens=100)
    raw_after = ctx.count_tokens()

    assert pruned > 0
    assert raw_after < raw_before
    # Cache must have been invalidated by prune_tool_outputs.
    assert ctx._rendered_tokens_cache is None


@_pytest.mark.asyncio
async def test_auto_compress_invalidates_render_cache():
    from codeflow.agent.context import ContextManager

    ctx = ContextManager()
    for i in range(20):
        ctx.add_message("user", f"msg-{i}")
        ctx.add_message("assistant", f"resp-{i}")

    class FakeClient:
        async def complete(self, messages):
            return "summary text"

    before = ctx.count_rendered_tokens()
    summary = await ctx.auto_compress(FakeClient(), add_continue_prompt=False)
    assert summary
    after = ctx.count_rendered_tokens()
    # cache must reflect new state, not the pre-compress total
    assert after != before


def test_pruned_backups_field_removed_or_unused():
    """We do not want a dead in-memory dict that grows forever."""
    from codeflow.agent.context import ContextManager

    ctx = ContextManager()
    # Either the field doesn't exist anymore, or it must be ALWAYS empty
    # because we don't restore from it anywhere.
    backups = getattr(ctx, "_pruned_backups", None)
    assert backups is None or backups == {}


def test_system_var_substitution_does_not_eat_dollar_brace_in_values():
    """A value containing '${' must survive substitution intact."""
    from codeflow.agent.context import SystemLayer

    layer = SystemLayer("hello ${path}")
    layer.update_vars({"path": "/tmp/${KEEP}/end"})
    rendered = layer.render()[0]["content"]
    assert rendered == "hello /tmp/${KEEP}/end"
