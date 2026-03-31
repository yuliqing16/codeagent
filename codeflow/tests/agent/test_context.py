import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from codeflow.agent.context import (
    ContextManager, Message, ToolCall, ConversationLayer,
    COMPRESSION_PROMPT
)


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


class TestPruneToolOutputs:
    """Test PRUNE mechanism for tool outputs (OpenCode-style)"""
    
    def test_prune_old_tool_outputs_basic(self):
        """Test basic pruning of old tool outputs"""
        ctx = ContextManager()
        
        # Add old tool outputs (should be pruned) - make them large enough
        for i in range(5):
            ctx.add_message(
                "assistant",
                tool_calls=[ToolCall(id=f"call-{i}", name="read_file", arguments="{}")]
            )
            # Create large content to exceed min_prune_tokens
            large_content = f"File content {i} " * 1000
            ctx.add_message("tool", large_content, tool_call_id=f"call-{i}")
        
        # Add recent messages (should be protected)
        ctx.add_message("user", "What does this file do?")
        ctx.add_message("assistant", "It defines a class.")
        
        # Prune with small thresholds for testing
        pruned = ctx.prune_tool_outputs(protect_tokens=1000, min_prune_tokens=100)
        
        # Should have pruned some old tool outputs
        assert pruned > 0
        
        # Check that old tool outputs are pruned
        for msg in ctx.messages[:8]:  # First 8 messages should be pruned
            if msg.role == "tool":
                assert msg.content == "[Tool output pruned to save context]"
    
    def test_prune_protects_recent_tool_outputs(self):
        """Test that recent tool outputs are protected"""
        ctx = ContextManager()
        
        # Add tool calls
        for i in range(3):
            ctx.add_message(
                "assistant",
                tool_calls=[ToolCall(id=f"call-{i}", name="grep", arguments="{}")]
            )
            ctx.add_message("tool", f"Result {i}", tool_call_id=f"call-{i}")
        
        # Prune with large protection threshold
        pruned = ctx.prune_tool_outputs(protect_tokens=100000, min_prune_tokens=1000)
        
        # Nothing should be pruned due to high protection
        assert pruned == 0
        assert len(ctx.messages) == 6
    
    def test_prune_respects_minimum_threshold(self):
        """Test that pruning respects minimum token threshold"""
        ctx = ContextManager()
        
        # Add small tool outputs (won't meet minimum threshold)
        ctx.add_message(
            "assistant",
            tool_calls=[ToolCall(id="call-1", name="ls", arguments="{}")]
        )
        ctx.add_message("tool", "file1.py\nfile2.py", tool_call_id="call-1")
        
        # Try to prune with high minimum
        pruned = ctx.prune_tool_outputs(protect_tokens=100, min_prune_tokens=50000)
        
        # Should not prune (below minimum)
        assert pruned == 0


class TestCompressionConfig:
    """Test compression configuration options"""
    
    def test_custom_compress_threshold(self):
        """Test custom compression threshold"""
        ctx = ContextManager(max_tokens=100000, compress_threshold=0.85)
        
        # Mock token count to exceed threshold
        with patch.object(ctx, 'count_rendered_tokens', return_value=86000):
            assert ctx.should_compress() is True
        
        with patch.object(ctx, 'count_rendered_tokens', return_value=84000):
            assert ctx.should_compress() is False
    
    def test_warn_threshold(self):
        """Test compression warning threshold"""
        ctx = ContextManager(max_tokens=100000, warn_threshold=0.80)
        
        with patch.object(ctx, 'count_rendered_tokens', return_value=81000):
            assert ctx.should_warn_compression() is True
        
        with patch.object(ctx, 'count_rendered_tokens', return_value=79000):
            assert ctx.should_warn_compression() is False
    
    def test_default_thresholds(self):
        """Test default threshold values"""
        ctx = ContextManager()
        
        assert ctx.compress_threshold == 0.85
        assert ctx.warn_threshold == 0.80


class TestCustomCompressionPrompt:
    """Test custom compression instructions"""
    
    def test_default_compression_prompt(self):
        """Test that default prompt is used without custom instructions"""
        ctx = ContextManager()
        
        messages = ctx._build_compression_messages([], custom_instructions=None)
        
        assert messages[0]["content"] == COMPRESSION_PROMPT
    
    def test_custom_compression_instructions(self):
        """Test custom instructions are appended to prompt"""
        ctx = ContextManager()
        custom = "Preserve all file paths and line numbers"
        
        messages = ctx._build_compression_messages([], custom_instructions=custom)
        
        assert custom in messages[0]["content"]
        assert COMPRESSION_PROMPT in messages[0]["content"]


class TestAutoCompressRetry:
    """Test retry logic for auto_compress"""
    
    @pytest.mark.asyncio
    async def test_retry_on_failure(self):
        """Test that compression retries on failure"""
        ctx = ContextManager()
        
        # Add messages to trigger compression (need more than 2)
        for i in range(5):
            ctx.add_message("user", f"Message {i}")
        
        # Mock model client to fail twice then succeed
        mock_client = MagicMock()
        mock_client.complete = AsyncMock(
            side_effect=[
                Exception("API Error"),
                Exception("Timeout"),
                "Summary of conversation"
            ]
        )
        
        result = await ctx.auto_compress(mock_client, max_retries=3)
        
        assert result == "Summary of conversation"
        assert mock_client.complete.call_count == 3
    
    @pytest.mark.asyncio
    async def test_retry_exhausted(self):
        """Test that compression fails after max retries"""
        ctx = ContextManager()
        
        for i in range(5):
            ctx.add_message("user", f"Message {i}")
        
        mock_client = MagicMock()
        mock_client.complete = AsyncMock(side_effect=Exception("Persistent error"))
        
        result = await ctx.auto_compress(mock_client, max_retries=2)
        
        assert result == ""
        assert mock_client.complete.call_count == 2


class TestContinuePrompt:
    """Test continue prompt after compression"""
    
    @pytest.mark.asyncio
    async def test_continue_prompt_added(self):
        """Test that continue prompt is added after auto compression"""
        ctx = ContextManager()
        
        # Add messages to trigger compression
        for i in range(5):
            ctx.add_message("user", f"Message {i}")
        
        mock_client = MagicMock()
        mock_client.complete = AsyncMock(return_value="Summary")
        
        await ctx.auto_compress(mock_client, add_continue_prompt=True)
        
        # Last message should be the continue prompt
        last_msg = ctx.messages[-1]
        assert last_msg.role == "user"
        assert "continue" in last_msg.content.lower()


class TestTokenBasedRetention:
    """Test token-based message retention"""
    
    def test_retention_by_tokens(self):
        """Test that retention uses token count not message count"""
        ctx = ContextManager()
        
        # Add messages with varying sizes
        ctx.add_message("user", "Short")
        ctx.add_message("assistant", "OK")
        ctx.add_message("user", "x" * 5000)  # Large message
        ctx.add_message("assistant", "y" * 5000)
        
        # Keep messages within 100 tokens budget - but it will keep at least the last one
        retained = ctx._get_messages_within_budget(max_tokens=100)
        
        # Should keep at least the last message
        assert len(retained) >= 1
        # Newest message should be prioritized
        assert retained[-1].content == "y" * 5000


class TestConversationLayerPrune:
    """Test ConversationLayer prune_older_messages by tokens"""
    
    def test_prune_by_token_budget(self):
        """Test pruning messages by token budget"""
        layer = ConversationLayer()
        
        # Add messages
        for i in range(10):
            layer.add_message(Message(role="user", content=f"Message {i} " * 100))
        
        initial_count = len(layer.messages)
        
        # Prune to keep only 500 tokens worth
        pruned_count = layer.prune_to_token_budget(max_tokens=500)
        
        assert pruned_count > 0
        assert len(layer.messages) < initial_count
