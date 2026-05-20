"""
TokenGuard v2 — Provider Adapters
"""

from tokenguard.providers.base import ProviderAdapter


class OpenRouterAdapter(ProviderAdapter):
    name = "openrouter"
    base_url = "https://openrouter.ai/api/v1"
    api_key_env = "OPENROUTER_API_KEY"


class OllamaCloudAdapter(ProviderAdapter):
    name = "ollama_cloud"
    base_url = "https://ollama.com/v1"
    api_key_env = "OLLAMA_API_KEY"


class GroqAdapter(ProviderAdapter):
    name = "groq"
    base_url = "https://api.groq.com/openai/v1"
    api_key_env = "GROQ_API_KEY"


class GoogleAdapter(ProviderAdapter):
    name = "google"
    base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
    api_key_env = "GOOGLE_API_KEY"


class OllamaLocalAdapter(ProviderAdapter):
    name = "ollama"
    base_url = "http://localhost:11434/v1"
    api_key_env = "OLLAMA_API_KEY"


class OpenAIAdapter(ProviderAdapter):
    name = "openai"
    base_url = "https://api.openai.com/v1"
    api_key_env = "OPENAI_API_KEY"


# Registry
PROVIDERS = {
    "openrouter": OpenRouterAdapter,
    "ollama_cloud": OllamaCloudAdapter,
    "groq": GroqAdapter,
    "google": GoogleAdapter,
    "ollama": OllamaLocalAdapter,
    "openai": OpenAIAdapter,
}


def get_provider(name: str, api_key: str, base_url: str | None = None) -> ProviderAdapter:
    """Get a provider adapter by name."""
    cls = PROVIDERS.get(name)
    if not cls:
        raise ValueError(f"Unknown provider: {name}. Available: {list(PROVIDERS.keys())}")
    return cls(api_key, base_url)
