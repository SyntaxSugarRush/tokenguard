"""
TokenGuard v2 — Two-Layer Cache

L1: In-memory LRU (fast, 1000 entries, 1hr TTL)
L2: SQLite disk cache (durable, 10000 entries, 24hr TTL)
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import deque
from typing import Any

from tokenguard.core.state import StateStore


class L1Cache:
    """In-memory LRU cache."""

    def __init__(self, max_size: int = 1000, default_ttl: int = 3600):
        self.max_size = max_size
        self.default_ttl = default_ttl
        self._data: dict[str, tuple[float, str]] = {}
        self._order: deque[str] = deque()
        self.hits = 0
        self.misses = 0

    def _key(self, prompt_hash: str, provider: str, model: str, **kwargs) -> str:
        raw = f"{provider}|{model}|{prompt_hash}|{json.dumps(kwargs, sort_keys=True, default=str)}"
        return hashlib.md5(raw.encode()).hexdigest()

    def get(self, prompt_hash: str, provider: str, model: str, **kwargs) -> str | None:
        k = self._key(prompt_hash, provider, model, **kwargs)
        if k in self._data:
            expiry, val = self._data[k]
            if time.time() < expiry:
                self.hits += 1
                return val
            del self._data[k]
        self.misses += 1
        return None

    def put(self, prompt_hash: str, provider: str, model: str, value: str,
            ttl: int | None = None, **kwargs):
        k = self._key(prompt_hash, provider, model, **kwargs)
        ttl = ttl if ttl is not None else self.default_ttl
        while len(self._data) >= self.max_size and self._order:
            old = self._order.popleft()
            self._data.pop(old, None)
        self._data[k] = (time.time() + ttl, value)
        self._order.append(k)

    def clear(self):
        self._data.clear()
        self._order.clear()
        self.hits = 0
        self.misses = 0

    @property
    def size(self) -> int:
        return len(self._data)

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return round(self.hits / total * 100, 1) if total > 0 else 0.0


class L2Cache:
    """SQLite-backed disk cache."""

    def __init__(self, state: StateStore, default_ttl: int = 86400):
        self.state = state
        self.default_ttl = default_ttl
        self.hits = 0
        self.misses = 0

    def _key(self, prompt_hash: str, provider: str, model: str, **kwargs) -> str:
        raw = f"{provider}|{model}|{prompt_hash}|{json.dumps(kwargs, sort_keys=True, default=str)}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, prompt_hash: str, provider: str, model: str, **kwargs) -> str | None:
        k = self._key(prompt_hash, provider, model, **kwargs)
        result = self.state.cache_get(k)
        if result is not None:
            self.hits += 1
        else:
            self.misses += 1
        return result

    def put(self, prompt_hash: str, provider: str, model: str, value: str,
            tokens_saved: int = 0, ttl: int | None = None, **kwargs):
        k = self._key(prompt_hash, provider, model, **kwargs)
        self.state.cache_put(k, provider, model, prompt_hash, value, tokens_saved, ttl or self.default_ttl)

    def clear(self):
        self.state.cache_clear()
        self.hits = 0
        self.misses = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return round(self.hits / total * 100, 1) if total > 0 else 0.0


class TieredCache:
    """L1 + L2 cache with unified interface."""

    def __init__(self, state: StateStore | None = None):
        self.state = state or StateStore()
        self.l1 = L1Cache()
        self.l2 = L2Cache(self.state)

    def get(self, prompt_hash: str, provider: str, model: str, **kwargs) -> str | None:
        # Try L1 first
        result = self.l1.get(prompt_hash, provider, model, **kwargs)
        if result is not None:
            return result
        # Try L2
        result = self.l2.get(prompt_hash, provider, model, **kwargs)
        if result is not None:
            # Promote to L1
            self.l1.put(prompt_hash, provider, model, result, **kwargs)
            return result
        return None

    def put(self, prompt_hash: str, provider: str, model: str, value: str,
            tokens_saved: int = 0, ttl: int | None = None, **kwargs):
        self.l1.put(prompt_hash, provider, model, value, ttl, **kwargs)
        self.l2.put(prompt_hash, provider, model, value, tokens_saved, ttl, **kwargs)

    def clear(self):
        self.l1.clear()
        self.l2.clear()

    def stats(self) -> dict:
        return {
            "l1_size": self.l1.size,
            "l1_hit_rate": self.l1.hit_rate,
            "l1_hits": self.l1.hits,
            "l1_misses": self.l1.misses,
            "l2_hit_rate": self.l2.hit_rate,
            "l2_hits": self.l2.hits,
            "l2_misses": self.l2.misses,
            "disk_cache": self.state.cache_stats(),
        }
