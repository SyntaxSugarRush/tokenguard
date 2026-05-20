"""
TokenGuard v2 — Provider Adapter Base Class
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any


class ProviderError(Exception):
    def __init__(self, provider: str, status: int, message: str):
        self.provider = provider
        self.status = status
        self.message = message
        super().__init__(f"{provider}: HTTP {status} — {message}")


class ProviderAdapter:
    """Base class for provider adapters."""

    name: str = "base"
    base_url: str = ""
    api_key_env: str = ""

    def __init__(self, api_key: str, base_url: str | None = None):
        self.api_key = api_key
        if base_url:
            self.base_url = base_url

    def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 2048,
        temperature: float = 0.7,
        response_format: dict | None = None,
        timeout: int = 60,
    ) -> dict[str, Any]:
        """Call the provider's chat/completions endpoint. Returns parsed JSON."""
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if response_format:
            payload["response_format"] = response_format

        body = json.dumps(payload).encode()
        req = urllib.request.Request(url, method="POST", data=body)
        for k, v in headers.items():
            req.add_header(k, v)

        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read())
                elapsed = time.monotonic() - t0
                return {
                    "text": data.get("choices", [{}])[0].get("message", {}).get("content", ""),
                    "usage": data.get("usage", {}),
                    "model": data.get("model", model),
                    "elapsed": elapsed,
                }
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:500]
            raise ProviderError(self.name, e.code, body)
        except Exception as e:
            raise ProviderError(self.name, 0, str(e))

    def list_models(self) -> list[dict[str, str]]:
        """List available models from this provider."""
        url = f"{self.base_url}/models"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
                models = data.get("data", [])
                return [{"id": m.get("id", ""), "name": m.get("id", "")} for m in models]
        except Exception:
            return []
