"""
TokenGuard v2 — Budget-Aware Model Selection

Selects the best model based on:
1. Task requirements
2. Current budget level
3. Provider availability
4. Model cost/efficiency ranking
"""

from __future__ import annotations

from tokenguard.core.budget import BudgetLevel

# Model tiers: (name, relative_cost, relative_quality)
MODEL_TIERS = {
    "openrouter": {
        "normal": "deepseek/deepseek-v4-flash:free",
        "cheap": "deepseek/deepseek-v4-flash:free",
        "minimal": "deepseek/deepseek-v4-flash:free",
    },
    "ollama_cloud": {
        "normal": "qwen3-coder:480b",
        "cheap": "devstral-2:123b",
        "minimal": "devstral-small-2:24b",
    },
    "groq": {
        "normal": "llama-3.3-70b-versatile",
        "cheap": "llama-3.1-8b-instant",
        "minimal": "llama-3.1-8b-instant",
    },
    "google": {
        "normal": "gemini-2.0-flash",
        "cheap": "gemini-2.0-flash-lite",
        "minimal": "gemini-2.0-flash-lite",
    },
    "ollama": {
        "normal": "llama3",
        "cheap": "llama3",
        "minimal": "phi3",
    },
}


def select_model(provider: str, budget_level: BudgetLevel, requested_model: str | None = None) -> str:
    """Select the appropriate model based on budget level."""
    if requested_model:
        return requested_model

    tier_map = {
        BudgetLevel.NORMAL: "normal",
        BudgetLevel.REDUCED: "normal",
        BudgetLevel.CONSTRAINED: "cheap",
        BudgetLevel.EMERGENCY: "minimal",
    }
    tier = tier_map.get(budget_level, "minimal")
    provider_models = MODEL_TIERS.get(provider, {})
    return provider_models.get(tier, provider_models.get("normal", ""))


def get_max_tokens(budget_level: BudgetLevel, requested_max: int | None = None) -> int:
    """Get the allowed max_tokens based on budget level."""
    limits = {
        BudgetLevel.NORMAL: 4096,
        BudgetLevel.REDUCED: 2048,
        BudgetLevel.CONSTRAINED: 1024,
        BudgetLevel.EMERGENCY: 512,
    }
    cap = limits.get(budget_level, 512)
    if requested_max is not None:
        return min(requested_max, cap)
    return cap
