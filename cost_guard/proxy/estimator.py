import tiktoken
from typing import List
from cost_guard.proxy.models import Message


# Hardcoded price table (per 1K input tokens)
PRICE_TABLE = {
    "gpt-4o": 0.005,
    "gpt-4": 0.03,
    "gpt-4-turbo": 0.01,
    "gpt-3.5-turbo": 0.0015,
    "claude-sonnet": 0.003,
    "claude-3-opus": 0.015,
    "claude-3-haiku": 0.00025,
}


def get_encoding_for_model(model: str) -> tiktoken.Encoding:
    """Get the appropriate tiktoken encoding for the given model."""
    if model.startswith("gpt-4"):
        return tiktoken.encoding_for_model("gpt-4")
    elif model.startswith("gpt-3.5"):
        return tiktoken.encoding_for_model("gpt-3.5-turbo")
    elif model.startswith("claude"):
        # Claude uses a different tokenizer, but we'll approximate with cl100k_base
        return tiktoken.get_encoding("cl100k_base")
    else:
        # Default to cl100k_base for unknown models
        return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str, model: str) -> int:
    """Count tokens in a text string for a given model."""
    encoding = get_encoding_for_model(model)
    return len(encoding.encode(text))


def count_message_tokens(message: Message, model: str) -> int:
    """Count tokens in a message, including role and content."""
    # Approximate token count for message structure
    # This is a simplified approach - actual token counting varies by provider
    tokens = count_tokens(message.role, model)
    tokens += count_tokens(message.content, model)
    # Add overhead for message formatting (approximate)
    tokens += 4  # Approximate overhead for role delimiters
    return tokens


def estimate_tokens(messages: List[Message], model: str) -> int:
    """Estimate total tokens for a list of messages."""
    total_tokens = 0
    for message in messages:
        total_tokens += count_message_tokens(message, model)
    # Add overhead for the overall request structure
    total_tokens += 3  # Approximate overhead for request framing
    return total_tokens


def estimate_cost(model: str, estimated_tokens: int) -> float:
    """Estimate cost in USD based on model and token count."""
    price_per_1k = PRICE_TABLE.get(model, 0.005)  # Default to gpt-4o pricing
    cost = (estimated_tokens / 1000) * price_per_1k
    return round(cost, 6)


def estimate_request_cost(messages: List[Message], model: str) -> dict:
    """
    Estimate token count and cost for a request.
    
    Returns:
        dict with keys: model, estimated_tokens, estimated_cost_usd
    """
    estimated_tokens = estimate_tokens(messages, model)
    estimated_cost = estimate_cost(model, estimated_tokens)
    
    return {
        "model": model,
        "estimated_tokens": estimated_tokens,
        "estimated_cost_usd": estimated_cost,
    }
