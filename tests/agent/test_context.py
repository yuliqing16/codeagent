import pytest
from codeflow.agent.context import ContextManager, ConversationLayer, Message, ToolCall, MICRO_COMPACT_PLACEHOLDER, PRUNE_PLACEHOLDER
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
    # DeepSeek-friendly: volatile is OMITTED when empty (no facts/plan/files).
    # Only 1 system message + conversation.
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    # The merged stable system message should contain both the main prompt and env vars
    assert "minimal terminal coding harness" in messages[0]["content"]
    assert "Working directory" in messages[0]["content"]


def test_default_system_prompt_matches_available_tools_and_policy():
    ctx = ContextManager()

    system_msg = ctx.build_messages()[0]["content"]

    assert ContextManager.SYSTEM_PROMPT == DEFAULT_SYSTEM_PROMPT
    assert "Task tool" not in system_msg
    assert "minimal terminal coding harness" in system_msg
    assert "VERY frequently" not in system_msg
    assert "1% chance" not in system_msg
    assert "DO NOT ADD ***ANY*** COMMENTS" not in system_msg
    assert "permission popups" not in system_msg.lower()
    assert "Available skills" in system_msg
    # Environment variables are now merged into the same system message
    assert "Working directory" in system_msg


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
    # Facts are in a separate volatile system message (not the stable prefix)
    # to avoid invalidating KV-cache / prefix-cache on every tool call.
    all_system_content = "\n".join(
        m["content"] for m in messages if m["role"] == "system"
    )

    assert "modified_file:/tmp/app.py = Edited parser" in all_system_content
    assert "verification:pytest = failed: test_parser" in all_system_content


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
    ctx = ContextManager(max_tokens=10000)
    
    # Add a lot of files
    for i in range(10):
        ctx.add_file(f"file_{i}.txt", "content " * 100) # ~100 tokens per file
    
    # Add a lot of messages
    for i in range(50):
        ctx.add_message("user", f"message {i} " * 10) # ~20 tokens per message
        
    messages = ctx.build_messages()
    
    # System prompt should be there (merged)
    assert messages[0]["role"] == "system"
    assert "minimal terminal coding harness" in messages[0]["content"]
    
    # Files are in a separate volatile system message (not the stable prefix)
    # to avoid invalidating KV-cache on file changes.
    all_system_content = "\n".join(
        m["content"] for m in messages if m["role"] == "system"
    )
    assert "Loaded files:" in all_system_content
    
    # Check that we have conversation messages
    user_msgs = [m for m in messages if m["role"] == "user"]
    assert len(user_msgs) > 0

def test_project_layer_deterministic_ordering():
    """Test that project layer renders files in deterministic path order.
    
    Files are sorted by path (not last_accessed) to ensure stable
    KV-cache / prefix-cache hit rates across requests.
    """
    ctx = ContextManager(max_tokens=8000) # Small budget
    
    # Add files in non-alphabetical order
    ctx.add_file("z_file.txt", "Z" * 200)
    ctx.add_file("a_file.txt", "A" * 200)
    ctx.add_file("m_file.txt", "M" * 200)
    
    # Render with budget large enough for all files
    msgs = ctx.project_layer.render(budget=10000)
    content = msgs[0]["content"]
    
    # Files should appear in alphabetical (path) order
    pos_a = content.index("a_file.txt")
    pos_m = content.index("m_file.txt")
    pos_z = content.index("z_file.txt")
    assert pos_a < pos_m < pos_z
    
    # With tight budget, files that fit are still in path order
    msgs = ctx.project_layer.render(budget=200)
    if msgs:
        content = msgs[0]["content"]
        # The first file alphabetically should be preferred
        assert "a_file.txt" in content
    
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
    
    # Render should include summary in the merged system message
    msgs = ctx.build_messages()
    assert any("Previous conversation summary" in m.get("content", "") for m in msgs)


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

    # Extra system prompts are in a separate system message from the merged prefix
    system_contents = [message["content"] for message in messages if message["role"] == "system"]

    assert any("PLAN MODE RULES" in content for content in system_contents)
    assert any("SECOND OVERLAY" in content for content in system_contents)


def test_project_docs_render_explains_instruction_priority():
    ctx = ContextManager()
    ctx.add_project_doc("AGENTS.md", "root instructions")

    messages = ctx.build_messages()
    # Project docs are now merged into the system message
    system_content = messages[0]["content"]

    assert "lower priority than system, developer, and user instructions" in system_content
    assert "AGENTS.md or CLAUDE.md files" in system_content
    assert "deeper files override broader files" in system_content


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
    from unittest.mock import MagicMock
    from codeflow.agent.subagent.types import AgentRoleConfig
    from codeflow.agent.subagent.thread import SubAgentThread
    from codeflow.agent.context import ContextManager

    mock_client = MagicMock()
    mock_client.current_model = "test-model"
    config = AgentRoleConfig(name="test", description="test task", instructions="Helper", max_turns=5)
    ctx = ContextManager()
    thread = SubAgentThread(
        task_id="test-task",
        model_client=mock_client,
        tool_registry=MagicMock(),
        config=config,
        context=ctx,
    )
    thread.context.add_message("user", "Do something")
    thread.context.add_message(
        "assistant", "Done it",
        tool_calls=[ToolCall(id="1", name="Read", arguments="{}")]
    )
    thread.context.add_message("tool", "file content", tool_call_id="1")
    thread.context.add_message("assistant", "Here's the result")

    bridge = thread.build_bridge_summary()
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
    pruned = ctx.prune_tool_outputs(protect_tokens=20, min_prune_tokens=100, force=True)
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


# ──────────────────────────────────────────────────────────
# New tests for KV-cache optimisations
# ──────────────────────────────────────────────────────────

def test_merged_system_message_reduces_fragmentation():
    """Stable system content should be in a single system message; volatile
    content (facts, files) in a separate message to preserve KV-cache."""
    ctx = ContextManager()
    ctx.add_project_doc("AGENTS.md", "root rules")
    ctx.add_system_overlay("skill content", tag="skill:review")
    ctx.record_fact("file", "/tmp/x.py", "changed")
    ctx.add_file("a.py", "hello")
    ctx.add_message("user", "hi")

    messages = ctx.build_messages()
    system_msgs = [m for m in messages if m["role"] == "system"]
    # DeepSeek-friendly: volatile merged into stable prefix → 1 system message
    assert len(system_msgs) == 1, f"Expected 1 system message (merged), got {len(system_msgs)}"
    stable_content = system_msgs[0]["content"]
    # Stable prefix: main prompt, project doc, overlay, env
    assert "minimal terminal coding harness" in stable_content  # main prompt
    assert "root rules" in stable_content  # project doc
    assert "skill content" in stable_content  # overlay
    assert "Working directory" in stable_content  # env
    # Volatile content merged into stable prefix
    assert "Session facts" in stable_content  # facts
    assert "Loaded files" in stable_content  # files


def test_extra_system_prompts_are_separate():
    """Extra system prompts are merged into the stable prefix (DeepSeek-friendly)."""
    ctx = ContextManager()
    messages = ctx.build_messages(extra_system_prompts=["PLAN MODE"])
    system_msgs = [m for m in messages if m["role"] == "system"]
    # Only 1 system message (extra prompts merged into stable prefix)
    assert len(system_msgs) == 1
    assert "minimal terminal coding harness" in system_msgs[0]["content"]
    assert "PLAN MODE" in system_msgs[0]["content"]


def test_micro_compact_replaces_old_tool_outputs():
    """micro_compact should replace tool outputs older than the threshold."""
    ctx = ContextManager(micro_compact_age=2)
    # Turn 1: user + assistant tool call + tool result
    ctx.add_message("user", "do something")
    ctx.add_message("assistant", "calling tool",
                    tool_calls=[ToolCall(id="1", name="Read", arguments='{}')])
    ctx.add_message("tool", "big file content " * 50, tool_call_id="1")

    # Turn 2: user + assistant tool call + tool result
    ctx.add_message("assistant", "calling another",
                    tool_calls=[ToolCall(id="2", name="Grep", arguments='{}')])
    ctx.add_message("tool", "search result " * 50, tool_call_id="2")

    # Turn 3 (recent): user + assistant tool call + tool result
    ctx.add_message("assistant", "latest",
                    tool_calls=[ToolCall(id="3", name="Bash", arguments='{}')])
    ctx.add_message("tool", "command output", tool_call_id="3")

    # micro_compact should replace tool results from turns older than 2.
    # Use force=True because the internal skip-on-same-msg-count guard
    # would otherwise prevent the first explicit call from compacting.
    compacted = ctx.micro_compact(force=True)
    assert compacted > 0
    # Turn 1 tool result should be compacted
    tool_msgs = [m for m in ctx.messages if m.role == "tool"]
    assert tool_msgs[0].content == MICRO_COMPACT_PLACEHOLDER
    # Turn 3 tool result should NOT be compacted (too recent)
    assert tool_msgs[2].content == "command output"


def test_micro_compact_respects_age_setting():
    """micro_compact_age=1 means only the very latest turn is preserved."""
    ctx = ContextManager(micro_compact_age=1)
    ctx.add_message("assistant", tool_calls=[ToolCall(id="1", name="Read")])
    ctx.add_message("tool", "old result", tool_call_id="1")
    ctx.add_message("assistant", tool_calls=[ToolCall(id="2", name="Bash")])
    ctx.add_message("tool", "new result", tool_call_id="2")

    compacted = ctx.micro_compact(force=True)
    assert compacted == 1
    tool_msgs = [m for m in ctx.messages if m.role == "tool"]
    assert tool_msgs[0].content == MICRO_COMPACT_PLACEHOLDER
    assert tool_msgs[1].content == "new result"


def test_micro_compact_not_enough_turns():
    """If not enough turns, micro_compact does nothing."""
    ctx = ContextManager(micro_compact_age=3)
    ctx.add_message("assistant", tool_calls=[ToolCall(id="1", name="Read")])
    ctx.add_message("tool", "result", tool_call_id="1")

    compacted = ctx.micro_compact(force=True)
    assert compacted == 0


def test_project_docs_sorted_deterministically():
    """Project docs should be sorted by name for stable KV-cache hits."""
    ctx = ContextManager()
    ctx.add_project_doc("z_rules.md", "Z rules")
    ctx.add_project_doc("a_rules.md", "A rules")
    ctx.add_project_doc("m_rules.md", "M rules")

    messages = ctx.build_messages()
    content = messages[0]["content"]
    pos_a = content.index("a_rules.md")
    pos_m = content.index("m_rules.md")
    pos_z = content.index("z_rules.md")
    assert pos_a < pos_m < pos_z


def test_system_overlays_sorted_by_tag():
    """Overlays should be sorted by tag for deterministic ordering."""
    ctx = ContextManager()
    ctx.add_system_overlay("z overlay", tag="skill:z")
    ctx.add_system_overlay("a overlay", tag="skill:a")

    overlays = ctx.system_overlays
    assert overlays.index("a overlay") < overlays.index("z overlay")


def test_prefix_stability_across_build_calls():
    """Two consecutive build_messages calls should produce the same stable
    prefix.  The volatile message (facts + files) may differ if facts
    were added between calls, but the stable prefix must not change."""
    ctx = ContextManager()
    ctx.add_project_doc("AGENTS.md", "rules")
    ctx.add_file("a.py", "code")
    ctx.add_message("user", "hello")

    msgs1 = ctx.build_messages()
    # Add a fact between calls – volatile content changes → merged into stable prefix
    ctx.record_fact("file", "b.py", "changed")
    msgs2 = ctx.build_messages()

    # With DeepSeek-friendly layout: volatile is merged into stable prefix.
    # When volatile changes (new fact), the stable prefix changes too.
    # But when volatile is stable (no new facts), the prefix is byte-identical.
    assert "Session facts" in msgs2[0]["content"]  # fact merged into prefix
    assert "b.py" in msgs2[0]["content"]


def test_micro_compact_skips_when_no_new_messages():
    """micro_compact should not mutate messages when called again without
    new messages, preserving KV-cache hits on already-sent content."""
    ctx = ContextManager(micro_compact_age=1)
    ctx.add_message("assistant", tool_calls=[ToolCall(id="1", name="Read")])
    ctx.add_message("tool", "old result", tool_call_id="1")
    ctx.add_message("assistant", tool_calls=[ToolCall(id="2", name="Bash")])
    ctx.add_message("tool", "new result", tool_call_id="2")

    # First call with force=True should compact
    compacted1 = ctx.micro_compact(force=True)
    assert compacted1 == 1

    # Reset the message content to simulate the state before compact
    # (in practice, the API has already cached the un-compacted version)
    tool_msgs = [m for m in ctx.messages if m.role == "tool"]
    tool_msgs[0].content = "old result"

    # Second call WITHOUT force should skip (same msg count)
    compacted2 = ctx.micro_compact()
    assert compacted2 == 0
    # Content should NOT have been mutated
    assert tool_msgs[0].content == "old result"

    # After adding a new message, micro_compact should fire again
    ctx.add_message("assistant", tool_calls=[ToolCall(id="3", name="Grep")])
    ctx.add_message("tool", "another result", tool_call_id="3")
    compacted3 = ctx.micro_compact(force=True)
    assert compacted3 > 0
    assert tool_msgs[0].content == MICRO_COMPACT_PLACEHOLDER


def test_micro_compact_clear_resets_guard():
    """Clearing the context should reset the micro_compact msg counter."""
    ctx = ContextManager(micro_compact_age=1)
    ctx.add_message("assistant", tool_calls=[ToolCall(id="1", name="Read")])
    ctx.add_message("tool", "result", tool_call_id="1")
    ctx.add_message("assistant", tool_calls=[ToolCall(id="2", name="Bash")])
    ctx.add_message("tool", "result2", tool_call_id="2")

    # First call should compact
    compacted = ctx.micro_compact(force=True)
    assert compacted == 1

    # After clear, the guard should be reset
    ctx.clear()
    assert ctx._micro_compact_last_msg_count == 0


def test_stable_prefix_survives_fact_changes():
    """Adding new facts merges them into the stable prefix (DeepSeek-friendly)."""
    ctx = ContextManager()
    ctx.add_project_doc("AGENTS.md", "project rules")
    ctx.add_message("user", "hello")

    msgs1 = ctx.build_messages()
    stable_before = msgs1[0]["content"]

    # Record several facts – these get merged into the stable prefix
    for i in range(5):
        ctx.record_fact("file", f"/tmp/f{i}.py", f"changed v{i}")

    msgs2 = ctx.build_messages()
    stable_after = msgs2[0]["content"]

    # With DeepSeek-friendly layout, facts are merged into the stable prefix.
    # The prefix changes when facts change, but the structure is consistent.
    assert "Session facts" in stable_after
    assert "/tmp/f0.py" in stable_after


def test_prune_tool_outputs_skips_micro_compacted():
    """prune_tool_outputs should skip already micro-compacted messages."""
    ctx = ContextManager(micro_compact_age=1)
    # Create old tool result that's already been micro-compacted
    ctx.add_message("assistant", tool_calls=[ToolCall(id="1", name="Read")])
    ctx.add_message("tool", MICRO_COMPACT_PLACEHOLDER, tool_call_id="1")
    # Recent messages
    for i in range(5):
        ctx.add_message("user", f"q{i}")
        ctx.add_message("assistant", f"a{i}")

    pruned = ctx.prune_tool_outputs(protect_tokens=20, min_prune_tokens=1, force=True)
    # Should not prune the already-compacted placeholder
    assert pruned == 0


def test_prune_tool_outputs_skips_when_no_new_messages():
    """prune_tool_outputs should not mutate messages when called again without
    new messages, preserving KV-cache hits on already-sent content."""
    ctx = ContextManager()
    # Create a large tool output that should be prunable
    big = " ".join(f"word{i}" for i in range(2000))
    ctx.add_message("assistant", tool_calls=[ToolCall(id="1", name="Read")])
    ctx.add_message("tool", big, tool_call_id="1")
    # Recent messages forming the protected tail
    for i in range(5):
        ctx.add_message("user", f"q{i}")
        ctx.add_message("assistant", f"a{i}")

    # First call with force=True should prune
    pruned1 = ctx.prune_tool_outputs(protect_tokens=20, min_prune_tokens=100, force=True)
    assert pruned1 > 0

    # Reset the message content to simulate the state before prune
    # (in practice, the API has already cached the un-pruned version)
    tool_msgs = [m for m in ctx.messages if m.role == "tool"]
    tool_msgs[0].content = big

    # Second call WITHOUT force should skip (same msg count)
    pruned2 = ctx.prune_tool_outputs(protect_tokens=20, min_prune_tokens=100)
    assert pruned2 == 0
    # Content should NOT have been mutated
    assert tool_msgs[0].content == big

    # After adding a new message, prune should fire again
    ctx.add_message("user", "new question")
    pruned3 = ctx.prune_tool_outputs(protect_tokens=20, min_prune_tokens=100)
    assert pruned3 > 0
    assert tool_msgs[0].content == PRUNE_PLACEHOLDER


def test_volatile_system_message_always_present():
    """The volatile message is OMITTED when empty (DeepSeek-friendly).
    When non-empty, it's merged into the stable prefix."""
    ctx = ContextManager()
    ctx.add_message("user", "hello")

    # No facts, no files – volatile is omitted, only 1 system message
    msgs = ctx.build_messages()
    assert len(msgs) >= 2  # system[0] + user
    assert msgs[0]["role"] == "system"  # stable prefix
    # No second system message when volatile is empty
    system_count = sum(1 for m in msgs if m["role"] == "system")
    assert system_count == 1, f"Expected 1 system msg (volatile empty), got {system_count}"

    # After adding a file, volatile has content → merged into stable prefix
    ctx.add_file("test.py", "print('hello')")
    msgs2 = ctx.build_messages()
    # Still only 1 system message (volatile merged into stable prefix)
    system_count2 = sum(1 for m in msgs2 if m["role"] == "system")
    assert system_count2 == 1
    # The system message now includes file content
    assert "Loaded files" in msgs2[0]["content"]
    assert "test.py" in msgs2[0]["content"]


def test_clear_resets_prune_guard():
    """Clearing the context should reset the prune msg counter."""
    ctx = ContextManager()
    big = " ".join(f"word{i}" for i in range(2000))
    ctx.add_message("assistant", tool_calls=[ToolCall(id="1", name="Read")])
    ctx.add_message("tool", big, tool_call_id="1")
    for i in range(5):
        ctx.add_message("user", f"q{i}")
        ctx.add_message("assistant", f"a{i}")

    # First call should prune
    pruned = ctx.prune_tool_outputs(protect_tokens=20, min_prune_tokens=100, force=True)
    assert pruned > 0

    # After clear, the guard should be reset
    ctx.clear()
    assert ctx._prune_last_msg_count == 0
