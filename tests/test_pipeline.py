"""
TokenGuard v2 — Tests
"""

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path



# --- Test State Store ---

def test_state_store_basic():
    from tokenguard.core.state import StateStore

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        store = StateStore(db_path)

        # Initial state
        usage = store.get_daily_usage()
        assert usage["requests_used"] == 0
        assert usage["tokens_used"] == 0

        # Increment
        store.increment_usage(requests=1, tokens=100)
        usage = store.get_daily_usage()
        assert usage["requests_used"] == 1
        assert usage["tokens_used"] == 100

        # Log request
        store.log_request("openrouter", "test-model", 50, 50, 100)
        logs = store.get_request_log(limit=1)
        assert len(logs) == 1
        assert logs[0]["provider"] == "openrouter"

        # Cache
        store.cache_put("key1", "openrouter", "model1", "hash1", "response1", 50, ttl=3600)
        result = store.cache_get("key1")
        assert result == "response1"

        # Cache miss
        result = store.cache_get("nonexistent")
        assert result is None

        # Cache stats
        stats = store.cache_stats()
        assert stats["total_entries"] == 1

        # Cleanup
        store.cache_clear()
        stats = store.cache_stats()
        assert stats["total_entries"] == 0

        store.close()
    finally:
        os.unlink(db_path)


# --- Test Budget Enforcer ---

def test_budget_limits():
    from tokenguard.core.budget import BudgetEnforcer, BudgetLimits, BudgetLevel
    from tokenguard.core.state import StateStore
    import tempfile, os

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        state = StateStore(db_path)
        limits = BudgetLimits(
            rpm=5,
            daily_requests=100,
            daily_tokens=10000,
        )
        limits.daily_tokens_internal = 9000
        limits.daily_requests_internal = 90

        enforcer = BudgetEnforcer(limits, state)
        status = enforcer.get_status()
        assert status.level == BudgetLevel.NORMAL
        assert status.tokens_remaining == 9000
        assert status.requests_remaining == 90

        enforcer.close()
    finally:
        os.unlink(db_path)


def test_budget_blocks_when_exhausted():
    from tokenguard.core.budget import BudgetEnforcer, BudgetLimits
    from tokenguard.core.state import StateStore
    import tempfile, os

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        state = StateStore(db_path)
        limits = BudgetLimits(daily_tokens=100, daily_requests=10)
        limits.daily_tokens_internal = 100
        limits.daily_requests_internal = 10

        enforcer = BudgetEnforcer(limits, state)

        # Use up the budget
        enforcer.state.increment_usage(requests=10, tokens=100)

        # Should be blocked
        allowed, reason = enforcer.check_request_allowed(10)
        assert not allowed
        assert "request limit" in reason.lower() or "token" in reason.lower()

        enforcer.close()
    finally:
        os.unlink(db_path)


def test_budget_levels():
    from tokenguard.core.budget import BudgetEnforcer, BudgetLevel
    from tokenguard.core.state import StateStore
    import tempfile, os

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        state = StateStore(db_path)
        enforcer = BudgetEnforcer(state=state)

        # Test level thresholds (internal limit = 900k)
        # NORMAL: <30% (<270k), REDUCED: 30-60% (270k-540k), CONSTRAINED: 60-80% (540k-720k), EMERGENCY: >80% (>720k)
        assert enforcer.get_budget_level(0) == BudgetLevel.NORMAL
        assert enforcer.get_budget_level(100_000) == BudgetLevel.NORMAL  # 11%
        assert enforcer.get_budget_level(300_000) == BudgetLevel.REDUCED  # 33%
        assert enforcer.get_budget_level(600_000) == BudgetLevel.CONSTRAINED  # 67%
        assert enforcer.get_budget_level(750_000) == BudgetLevel.EMERGENCY  # 83%

        enforcer.close()
    finally:
        os.unlink(db_path)


# --- Test Tokenizer ---

def test_token_counting():
    from tokenguard.core.tokenizer import count_tokens, count_messages_tokens

    # Basic token counting
    text = "Hello world, this is a test."
    tokens = count_tokens(text)
    assert tokens > 0

    # Messages
    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Hello!"},
    ]
    msg_tokens = count_messages_tokens(messages)
    assert msg_tokens > 0


# --- Test Compressor ---

def test_compression():
    from tokenguard.core.compressor import compress_messages, estimate_savings

    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Hello!"},
        {"role": "assistant", "content": "Hi there!"},
        {"role": "user", "content": "How are you?"},
        {"role": "assistant", "content": "I'm doing well, thanks!"},
    ]

    # Truncation
    compressed = compress_messages(messages, max_messages=3)
    assert len(compressed) <= 3

    # Dedup
    dup_messages = [
        {"role": "user", "content": "Hello. Hello. Hello."},
    ]
    compressed = compress_messages(dup_messages, max_messages=10, dedup=True)
    assert compressed[0]["content"].count("Hello") == 1

    # Savings
    savings = estimate_savings(messages, compressed)
    assert "original_chars" in savings
    assert "compressed_chars" in savings


# --- Test Cache ---

def test_l1_cache():
    from tokenguard.core.cache import L1Cache

    cache = L1Cache(max_size=3, default_ttl=60)

    # Put and get
    cache.put("hash1", "openrouter", "model1", "response1")
    assert cache.get("hash1", "openrouter", "model1") == "response1"

    # Miss
    assert cache.get("hash2", "openrouter", "model1") is None

    # LRU eviction
    cache.put("hash2", "openrouter", "model1", "response2")
    cache.put("hash3", "openrouter", "model1", "response3")
    cache.put("hash4", "openrouter", "model1", "response4")  # evicts hash1
    assert cache.get("hash1", "openrouter", "model1") is None
    assert cache.get("hash4", "openrouter", "model1") == "response4"

    # Hit rate
    assert cache.hit_rate > 0

    # Clear
    cache.clear()
    assert cache.size == 0


# --- Test Model Selector ---

def test_model_selection():
    from tokenguard.core.model_selector import select_model, get_max_tokens
    from tokenguard.core.budget import BudgetLevel

    # Normal budget -> normal model
    model = select_model("ollama_cloud", BudgetLevel.NORMAL)
    assert model == "qwen3-coder:480b"

    # Emergency -> minimal model
    model = select_model("ollama_cloud", BudgetLevel.EMERGENCY)
    assert model == "devstral-small-2:24b"

    # Max tokens
    assert get_max_tokens(BudgetLevel.NORMAL) == 4096
    assert get_max_tokens(BudgetLevel.EMERGENCY) == 512
    assert get_max_tokens(BudgetLevel.NORMAL, requested_max=100) == 100


# --- Test Config ---

def test_config_loading():
    from tokenguard.config import load_config

    config = load_config()
    assert "budget" in config
    assert "providers" in config
    assert "provider_priority" in config
    assert config["budget"]["rpm"] == 5


# --- Test Provider Registry ---

def test_provider_registry():
    from tokenguard.providers import PROVIDERS, get_provider

    assert "openrouter" in PROVIDERS
    assert "ollama_cloud" in PROVIDERS
    assert "groq" in PROVIDERS

    # Get provider (without API key)
    adapter = get_provider("openrouter", "test-key")
    assert adapter.name == "openrouter"
    assert adapter.api_key == "test-key"


if __name__ == "__main__":
    print("Running TokenGuard v2 tests...")

    tests = [
        test_state_store_basic,
        test_budget_limits,
        test_budget_blocks_when_exhausted,
        test_budget_levels,
        test_token_counting,
        test_compression,
        test_l1_cache,
        test_model_selection,
        test_config_loading,
        test_provider_registry,
    ]

    passed = 0
    failed = 0
    for test in tests:
        try:
            test()
            print(f"  PASS: {test.__name__}")
            passed += 1
        except Exception as e:
            print(f"  FAIL: {test.__name__}: {e}")
            failed += 1

    print(f"\nResults: {passed} passed, {failed} failed out of {len(tests)}")
    if failed > 0:
        exit(1)
