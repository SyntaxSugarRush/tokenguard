"""
TokenGuard v2 — Request Pipeline

Orchestrates all components:
1. Token estimation
2. Budget check
3. Cache lookup
4. Context compression
5. Model selection
6. Rate limiting
7. Provider call with fallback
8. Token reconciliation
9. Usage persistence
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any

from tokenguard.core.budget import BudgetEnforcer, BudgetLimits
from tokenguard.core.cache import TieredCache
from tokenguard.core.compressor import compress_messages
from tokenguard.core.model_selector import get_max_tokens, select_model
from tokenguard.core.state import StateStore
from tokenguard.core.tokenizer import count_messages_tokens, estimate_request_tokens
from tokenguard.config import get_api_key, load_config
from tokenguard.providers import get_provider
from tokenguard.providers.base import ProviderError

logger = logging.getLogger("tokenguard.pipeline")


class RequestPipeline:
    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or load_config()

        # Budget
        budget_cfg = self.config.get("budget", {})
        self.limits = BudgetLimits(
            rpm=budget_cfg.get("rpm", 5),
            daily_requests=budget_cfg.get("daily_requests", 500),
            daily_tokens=budget_cfg.get("daily_tokens", 1_000_000),
            min_interval_seconds=budget_cfg.get("min_interval_seconds", 13.0),
        )
        safety = budget_cfg.get("safety_margin_pct", 0.90)
        self.limits.rpm_internal = max(1, int(self.limits.rpm * safety))
        self.limits.daily_requests_internal = int(self.limits.daily_requests * safety)
        self.limits.daily_tokens_internal = int(self.limits.daily_tokens * safety)

        self.state = StateStore()
        self.enforcer = BudgetEnforcer(self.limits, self.state)
        self.cache = TieredCache(self.state)

        # Compression
        comp_cfg = self.config.get("compression", {})
        self.compression_enabled = comp_cfg.get("enabled", True)
        self.max_messages = comp_cfg.get("max_messages", 10)
        self.strip_sections = comp_cfg.get("strip_sections", True)
        self.dedup = comp_cfg.get("dedup", True)

    def process_request(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        provider: str | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.7,
        response_format: str | dict | None = None,
        priority: str = "medium",
    ) -> dict[str, Any]:
        """Process a request through the full pipeline."""
        t_start = time.monotonic()

        # 1. Get budget status
        budget_status = self.enforcer.get_status()
        logger.info(f"Budget: {budget_status.tokens_pct_used}% used, level={budget_status.level.value}")

        # 2. Adaptive max_tokens
        if max_tokens is None:
            max_tokens = budget_status.max_tokens_allowed
        else:
            max_tokens = min(max_tokens, budget_status.max_tokens_allowed)

        # 3. Context compression
        if self.compression_enabled:
            messages = compress_messages(
                messages,
                max_messages=self.max_messages,
                strip_sections=self.strip_sections,
                dedup=self.dedup,
            )

        # 4. Token estimation
        effective_model = model or "gpt-4"
        estimated_tokens = estimate_request_tokens(messages, max_tokens, effective_model)

        # 5. Budget check
        allowed, reason = self.enforcer.check_request_allowed(estimated_tokens)
        if not allowed:
            logger.warning(f"Request blocked: {reason}")
            return {
                "error": True,
                "reason": reason,
                "budget_status": {
                    "level": budget_status.level.value,
                    "tokens_used": budget_status.tokens_used,
                    "tokens_remaining": budget_status.tokens_remaining,
                    "tokens_pct_used": budget_status.tokens_pct_used,
                },
                "choices": [{"message": {"content": f"[TokenGuard BLOCKED: {reason}]"}, "finish_reason": "budget_exceeded"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }

        # 6. Cache lookup
        prompt_text = json.dumps(messages, sort_keys=True)
        prompt_hash = hashlib.md5(prompt_text.encode()).hexdigest()
        provider_name = provider or self.config.get("provider_priority", ["openrouter"])[0]
        effective_model = select_model(provider_name, budget_status.level, model)

        cached = self.cache.get(prompt_hash, provider_name, effective_model,
                                 max_tokens=max_tokens, temperature=temperature)
        if cached is not None:
            logger.info("Cache HIT")
            self.enforcer.record_request(
                provider=provider_name, model=effective_model,
                prompt_tokens=0, completion_tokens=0, total_tokens=0,
                cached=True, status="cache_hit"
            )
            return {
                "choices": [{"message": {"content": cached}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "cached": True,
                "model": effective_model,
                "provider": provider_name,
            }

        # 7. Reserve tokens
        self.enforcer.reserve_tokens(estimated_tokens)

        # 8. Rate limit wait
        if not self.enforcer.wait_for_slot():
            return {
                "error": True,
                "reason": "Rate limit timeout",
                "choices": [{"message": {"content": "[TokenGuard: Rate limit timeout]"}, "finish_reason": "rate_limited"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }

        # 9. Resolve response format
        rf = None
        if response_format == "json":
            rf = {"type": "json_object"}
        elif isinstance(response_format, dict):
            rf = response_format

        # 10. Call provider with fallback
        result = self._call_with_fallback(
            provider_name=provider_name,
            model=effective_model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            response_format=rf,
        )

        if result.get("error"):
            return result

        # 11. Reconcile tokens
        actual_usage = result.get("usage", {})
        actual_total = actual_usage.get("total_tokens", estimated_tokens)
        self.enforcer.reconcile_tokens(estimated_tokens, actual_total)

        # 12. Cache the response
        tokens_saved = max(0, estimated_tokens - actual_usage.get("prompt_tokens", 0))
        self.cache.put(
            prompt_hash, provider_name, effective_model,
            result["text"], tokens_saved=tokens_saved
        )

        # 13. Record usage
        self.enforcer.record_request(
            provider=result.get("provider", provider_name),
            model=result.get("model", effective_model),
            prompt_tokens=actual_usage.get("prompt_tokens", 0),
            completion_tokens=actual_usage.get("completion_tokens", 0),
            total_tokens=actual_total,
            cached=False,
            status="ok",
        )

        elapsed = time.monotonic() - t_start
        result["elapsed"] = round(elapsed, 3)
        result["budget_status"] = {
            "level": budget_status.level.value,
            "tokens_pct_used": budget_status.tokens_pct_used,
        }

        return result

    def _call_with_fallback(
        self,
        provider_name: str,
        model: str,
        messages: list[dict],
        max_tokens: int,
        temperature: float,
        response_format: dict | None,
    ) -> dict[str, Any]:
        """Try providers in priority order."""
        priority = self.config.get("provider_priority", [provider_name])
        if provider_name not in priority:
            priority = [provider_name] + priority

        last_error = None
        for pname in priority:
            providers_cfg = self.config.get("providers", {})
            pcfg = providers_cfg.get(pname, {})
            if not pcfg.get("enabled", False) and pname != provider_name:
                continue

            api_key = get_api_key(pcfg)
            if not api_key:
                logger.debug(f"No API key for {pname}, skipping")
                continue

            try:
                adapter = get_provider(pname, api_key, pcfg.get("base_url"))
                effective_model = model if pname == provider_name else pcfg.get("default_model", model)
                if not effective_model:
                    continue

                logger.info(f"Calling {pname}/{effective_model}")
                resp = adapter.chat_completion(
                    model=effective_model,
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    response_format=response_format,
                )
                return {
                    "text": resp["text"],
                    "usage": resp.get("usage", {}),
                    "model": resp.get("model", effective_model),
                    "provider": pname,
                    "choices": [{"message": {"content": resp["text"]}, "finish_reason": "stop"}],
                }
            except ProviderError as e:
                logger.warning(f"{pname} failed: {e}")
                last_error = e
                continue
            except Exception as e:
                logger.warning(f"{pname} error: {e}")
                last_error = e
                continue

        return {
            "error": True,
            "reason": f"All providers failed. Last: {last_error}",
            "choices": [{"message": {"content": f"[TokenGuard: All providers failed]"}, "finish_reason": "error"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }

    def get_status(self) -> dict:
        """Get full system status."""
        budget = self.enforcer.get_status()
        cache_stats = self.cache.stats()
        return {
            "budget": {
                "level": budget.level.value,
                "requests_used": budget.requests_used,
                "requests_limit": budget.requests_limit,
                "requests_remaining": budget.requests_remaining,
                "tokens_used": budget.tokens_used,
                "tokens_limit": budget.tokens_limit,
                "tokens_remaining": budget.tokens_remaining,
                "tokens_pct_used": budget.tokens_pct_used,
                "max_tokens_allowed": budget.max_tokens_allowed,
                "model_tier": budget.model_tier,
            },
            "cache": cache_stats,
        }

    def close(self):
        self.state.close()
