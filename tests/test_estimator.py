import pytest
from cost_guard.proxy.estimator import (
    count_tokens,
    estimate_tokens,
    estimate_cost,
    estimate_request_cost,
)
from cost_guard.proxy.models import Message


class TestCountTokens:
    def test_count_tokens_simple_text(self):
        """Test token counting for simple text."""
        text = "Hello, world!"
        tokens = count_tokens(text, "gpt-4o")
        assert tokens > 0
        assert isinstance(tokens, int)
    
    def test_count_tokens_empty_string(self):
        """Test token counting for empty string."""
        text = ""
        tokens = count_tokens(text, "gpt-4o")
        assert tokens == 0
    
    def test_count_tokens_long_text(self):
        """Test token counting for longer text."""
        text = "This is a longer text that should have more tokens than a simple greeting."
        tokens = count_tokens(text, "gpt-4o")
        assert tokens > 10


class TestEstimateTokens:
    def test_estimate_tokens_single_message(self):
        """Test token estimation for a single message."""
        messages = [
            Message(role="user", content="Hello, how are you?")
        ]
        tokens = estimate_tokens(messages, "gpt-4o")
        assert tokens > 0
        assert isinstance(tokens, int)
    
    def test_estimate_tokens_multiple_messages(self):
        """Test token estimation for multiple messages."""
        messages = [
            Message(role="user", content="Hello!"),
            Message(role="assistant", content="Hi there! How can I help?"),
            Message(role="user", content="What's the weather like?"),
        ]
        tokens = estimate_tokens(messages, "gpt-4o")
        assert tokens > 0
        assert isinstance(tokens, int)
    
    def test_estimate_tokens_empty_messages(self):
        """Test token estimation for empty messages list."""
        messages = []
        tokens = estimate_tokens(messages, "gpt-4o")
        # Should return only the overhead tokens
        assert tokens >= 0


class TestEstimateCost:
    def test_estimate_cost_gpt4o(self):
        """Test cost estimation for GPT-4o."""
        cost = estimate_cost("gpt-4o", 1000)
        assert cost == 0.005  # $0.005 per 1K tokens
    
    def test_estimate_cost_claude_sonnet(self):
        """Test cost estimation for Claude Sonnet."""
        cost = estimate_cost("claude-sonnet", 1000)
        assert cost == 0.003  # $0.003 per 1K tokens
    
    def test_estimate_cost_unknown_model(self):
        """Test cost estimation for unknown model (should use default)."""
        cost = estimate_cost("unknown-model", 1000)
        assert cost == 0.005  # Default to gpt-4o pricing
    
    def test_estimate_cost_fractional_tokens(self):
        """Test cost estimation with fractional token count."""
        cost = estimate_cost("gpt-4o", 500)
        assert cost == 0.0025  # Half of $0.005


class TestEstimateRequestCost:
    def test_estimate_request_cost_complete(self):
        """Test complete request cost estimation."""
        messages = [
            Message(role="user", content="What is the capital of France?")
        ]
        result = estimate_request_cost(messages, "gpt-4o")
        
        assert "model" in result
        assert "estimated_tokens" in result
        assert "estimated_cost_usd" in result
        assert result["model"] == "gpt-4o"
        assert result["estimated_tokens"] > 0
        assert result["estimated_cost_usd"] >= 0
    
    def test_estimate_request_cost_claude(self):
        """Test request cost estimation for Claude."""
        messages = [
            Message(role="user", content="Explain quantum computing.")
        ]
        result = estimate_request_cost(messages, "claude-sonnet")
        
        assert result["model"] == "claude-sonnet"
        assert result["estimated_tokens"] > 0
        assert result["estimated_cost_usd"] >= 0
    
    def test_estimate_request_cost_long_conversation(self):
        """Test request cost estimation for longer conversation."""
        messages = [
            Message(role="user", content="Let's discuss machine learning."),
            Message(role="assistant", content="Sure! What aspect interests you?"),
            Message(role="user", content="Tell me about neural networks."),
            Message(role="assistant", content="Neural networks are computing systems inspired by biological neural networks."),
            Message(role="user", content="How do they learn?"),
        ]
        result = estimate_request_cost(messages, "gpt-4o")
        
        assert result["estimated_tokens"] > 50  # Should have many tokens
        assert result["estimated_cost_usd"] > 0
