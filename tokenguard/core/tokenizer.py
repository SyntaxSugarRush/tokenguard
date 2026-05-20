"""
TokenGuard v2 — Token Estimation & Counting

Uses tiktoken for accurate token counting. Falls back to chars//4 if tiktoken
is not available.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("tokenguard.tokenizer")

# Try to import tiktoken; fall back to rough estimation
try:
    import tiktoken
    _HAS_TIKTOKEN = True
except ImportError:
    _HAS_TIKTOKEN = False
    logger.warning("tiktoken not available, using chars//4 fallback for token estimation")


def get_encoder(model: str = "gpt-4"):
    """Get a tiktoken encoder for the given model."""
    if not _HAS_TIKTOKEN:
        return None
    try:
        return tiktoken.encoding_for_model(model)
    except KeyError:
        return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str, model: str = "gpt-4") -> int:
    """Count tokens in a text string."""
    if _HAS_TIKTOKEN:
        enc = get_encoder(model)
        if enc:
            return len(enc.encode(text))
    return max(1, len(text) // 4)


def count_messages_tokens(messages: list[dict[str, Any]], model: str = "gpt-4") -> int:
    """Count tokens in a message list (OpenAI chat format)."""
    if _HAS_TIKTOKEN:
        enc = get_encoder(model)
        if enc:
            total = 0
            for msg in messages:
                total += 4  # per-message overhead
                content = msg.get("content", "")
                if isinstance(content, str):
                    total += len(enc.encode(content))
                elif isinstance(content, list):
                    for part in content:
                        if isinstance(part, dict) and part.get("type") == "text":
                            total += len(enc.encode(part.get("text", "")))
                total += len(enc.encode(msg.get("role", "")))
            total += 2  # priming
            return total
    # Fallback
    total_chars = sum(len(str(m.get("content", ""))) for m in messages)
    return max(1, total_chars // 4)


def estimate_request_tokens(messages: list[dict[str, Any]], max_tokens: int = 2048, model: str = "gpt-4") -> int:
    """Estimate total tokens for a request (prompt + expected completion)."""
    prompt_tokens = count_messages_tokens(messages, model)
    return prompt_tokens + max_tokens
