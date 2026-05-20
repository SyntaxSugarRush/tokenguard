"""
TokenGuard v2 — Token Budget Enforcement Engine

Enforces hard limits on:
- Requests per minute (sliding window)
- Requests per day
- Tokens per day

All checks happen BEFORE a request is sent. Token reservation + reconciliation
ensures no overspend.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum

from tokenguard.core.state import StateStore


class BudgetLevel(Enum):
    NORMAL = "normal"           # >70% remaining
    REDUCED = "reduced"         # 40-70%
    CONSTRAINED = "constrained" # 20-40%
    EMERGENCY = "emergency"     # <20%


@dataclass
class BudgetLimits:
    rpm: int = 5
    rpm_internal: int = 4        # safety margin
    daily_requests: int = 500
    daily_requests_internal: int = 450
    daily_tokens: int = 1_000_000
    daily_tokens_internal: int = 900_000
    min_interval_seconds: float = 13.0  # 5 req/min = 12s, +1s safety


@dataclass
class BudgetStatus:
    level: BudgetLevel
    requests_used: int
    requests_limit: int
    requests_remaining: int
    tokens_used: int
    tokens_limit: int
    tokens_remaining: int
    tokens_pct_used: float
    max_tokens_allowed: int      # adaptive: how many tokens this request can use
    model_tier: str              # "normal", "cheap", "minimal"


class BudgetEnforcer:
    def __init__(self, limits: BudgetLimits | None = None, state: StateStore | None = None):
        self.limits = limits or BudgetLimits()
        self.state = state or StateStore()
        self._request_timestamps: deque[float] = deque()

    def get_budget_level(self, tokens_used: int) -> BudgetLevel:
        pct = tokens_used / self.limits.daily_tokens_internal
        if pct < 0.30:
            return BudgetLevel.NORMAL
        elif pct < 0.60:
            return BudgetLevel.REDUCED
        elif pct < 0.80:
            return BudgetLevel.CONSTRAINED
        else:
            return BudgetLevel.EMERGENCY

    def get_status(self) -> BudgetStatus:
        usage = self.state.get_daily_usage()
        requests_used = usage["requests_used"]
        tokens_used = usage["tokens_used"]
        level = self.get_budget_level(tokens_used)

        # Adaptive max_tokens based on budget level
        max_tokens_map = {
            BudgetLevel.NORMAL: 4096,
            BudgetLevel.REDUCED: 2048,
            BudgetLevel.CONSTRAINED: 1024,
            BudgetLevel.EMERGENCY: 512,
        }
        model_tier_map = {
            BudgetLevel.NORMAL: "normal",
            BudgetLevel.REDUCED: "normal",
            BudgetLevel.CONSTRAINED: "cheap",
            BudgetLevel.EMERGENCY: "minimal",
        }

        tokens_remaining = max(0, self.limits.daily_tokens_internal - tokens_used)
        requests_remaining = max(0, self.limits.daily_requests_internal - requests_used)

        return BudgetStatus(
            level=level,
            requests_used=requests_used,
            requests_limit=self.limits.daily_requests_internal,
            requests_remaining=requests_remaining,
            tokens_used=tokens_used,
            tokens_limit=self.limits.daily_tokens_internal,
            tokens_remaining=tokens_remaining,
            tokens_pct_used=round(tokens_used / self.limits.daily_tokens_internal * 100, 1),
            max_tokens_allowed=max_tokens_map[level],
            model_tier=model_tier_map[level],
        )

    def check_request_allowed(self, estimated_tokens: int) -> tuple[bool, str]:
        """Check if a request is allowed. Returns (allowed, reason)."""
        status = self.get_status()

        # Check daily request limit
        if status.requests_remaining <= 0:
            return False, f"Daily request limit reached ({status.requests_used}/{status.requests_limit})"

        # Check daily token limit
        if estimated_tokens > status.tokens_remaining:
            return False, (
                f"Insufficient token budget: need {estimated_tokens}, "
                f"have {status.tokens_remaining} remaining"
            )

        # Check RPM via sliding window
        now = time.time()
        while self._request_timestamps and self._request_timestamps[0] < now - 60:
            self._request_timestamps.popleft()

        if len(self._request_timestamps) >= self.limits.rpm_internal:
            wait = 60 - (now - self._request_timestamps[0]) + 0.5
            return False, f"RPM limit reached, wait {wait:.1f}s"

        # Check minimum interval
        if self._request_timestamps:
            elapsed = now - self._request_timestamps[-1]
            if elapsed < self.limits.min_interval_seconds:
                wait = self.limits.min_interval_seconds - elapsed
                return False, f"Minimum interval not met, wait {wait:.1f}s"

        return True, "ok"

    def wait_for_slot(self, timeout: float = 65.0) -> bool:
        """Block until a request slot is available. Returns False on timeout."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            allowed, reason = self.check_request_allowed(estimated_tokens=0)
            if allowed:
                return True
            if "wait" in reason.lower():
                # Extract wait time
                import re
                m = re.search(r'wait ([\d.]+)s', reason)
                if m:
                    time.sleep(min(float(m.group(1)), 1.0))
                else:
                    time.sleep(0.5)
            else:
                return False  # hard limit, can't wait it out
        return False

    def reserve_tokens(self, estimated_tokens: int):
        """Reserve tokens before sending a request."""
        self.state.increment_usage(tokens=estimated_tokens)
        self._request_timestamps.append(time.time())

    def reconcile_tokens(self, estimated_tokens: int, actual_tokens: int):
        """Adjust reservation after getting actual usage from provider."""
        delta = actual_tokens - estimated_tokens
        if delta != 0:
            self.state.increment_usage(tokens=delta)

    def record_request(self, provider: str, model: str, prompt_tokens: int,
                       completion_tokens: int, total_tokens: int,
                       cached: bool = False, status: str = "ok"):
        """Log a completed request."""
        if not cached:
            self.state.increment_usage(requests=1)
        self.state.log_request(
            provider=provider, model=model,
            prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
            total_tokens=total_tokens, cached=cached, status=status
        )

    def close(self):
        self.state.close()
