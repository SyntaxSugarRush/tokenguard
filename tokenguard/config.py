"""
TokenGuard v2 — Configuration Loader
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path.home() / ".tokenguard" / "config.yaml"

DEFAULT_CONFIG: dict[str, Any] = {
    "proxy": {
        "host": "127.0.0.1",
        "port": 9100,
    },
    "budget": {
        "rpm": 5,
        "daily_requests": 500,
        "daily_tokens": 1_000_000,
        "safety_margin_pct": 0.90,  # use 90% of hard limit
        "min_interval_seconds": 13.0,
    },
    "cache": {
        "l1_max_size": 1000,
        "l1_ttl_seconds": 3600,
        "l2_enabled": True,
        "l2_ttl_seconds": 86400,
    },
    "compression": {
        "enabled": True,
        "max_messages": 10,
        "strip_sections": True,
        "dedup": True,
    },
    "providers": {
        "openrouter": {
            "base_url": "https://openrouter.ai/api/v1",
            "api_key_env": "OPENROUTER_API_KEY",
            "default_model": "deepseek/deepseek-v4-flash:free",
            "enabled": True,
        },
        "ollama_cloud": {
            "base_url": "https://ollama.com/v1",
            "api_key_env": "OLLAMA_API_KEY",
            "default_model": "qwen3-coder:480b",
            "enabled": True,
        },
        "groq": {
            "base_url": "https://api.groq.com/openai/v1",
            "api_key_env": "GROQ_API_KEY",
            "default_model": "llama-3.3-70b-versatile",
            "enabled": False,
        },
        "google": {
            "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
            "api_key_env": "GOOGLE_API_KEY",
            "default_model": "gemini-2.0-flash",
            "enabled": False,
        },
        "ollama": {
            "base_url": "http://localhost:11434/v1",
            "api_key_env": "OLLAMA_API_KEY",
            "default_model": "llama3",
            "enabled": False,
        },
    },
    "provider_priority": ["openrouter", "ollama_cloud", "groq", "google", "ollama"],
}


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load config from YAML file, falling back to defaults."""
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    config = dict(DEFAULT_CONFIG)

    if path.exists():
        try:
            user_config = yaml.safe_load(path.read_text())
            if isinstance(user_config, dict):
                _deep_update(config, user_config)
        except Exception:
            pass

    return config


def _deep_update(base: dict, override: dict) -> None:
    for k, v in override.items():
        if isinstance(v, dict) and k in base and isinstance(base[k], dict):
            _deep_update(base[k], v)
        else:
            base[k] = v


def get_api_key(provider_cfg: dict) -> str:
    """Get API key from env or .env file."""
    env_var = provider_cfg.get("api_key_env", "")
    key = os.environ.get(env_var, "")
    if not key:
        for env_path in [Path.home() / ".tokenguard" / ".env", Path.home() / ".hermes" / ".env"]:
            if env_path.exists():
                for line in env_path.read_text().splitlines():
                    line = line.strip()
                    if line.startswith(f"{env_var}") and "=" in line and not line.startswith("#"):
                        key = line.split("=", 1)[1].strip().strip('"').strip("'")
                        break
            if key:
                break
    return key
