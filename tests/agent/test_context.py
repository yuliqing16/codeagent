import pytest
from codeflow.agent.context import ContextManager, ConversationLayer, Message, ToolCall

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


def test_add_file():
    ctx = ContextManager()
    ctx.add_file("/path/to/file.py", "print('hello')")
    
    assert "/path/to/file.py" in ctx.files
    assert ctx.files["/path/to/file.py"].content == "print('hello')"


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
    assert "You are an interactive CLI tool" in messages[0]["content"]
    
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
