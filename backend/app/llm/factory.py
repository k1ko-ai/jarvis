"""Build an adapter from a ``providers`` row. Keys come from SecretStore, never from the DB."""

from __future__ import annotations

from typing import Any

import httpx2

from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMProvider
from app.llm.errors import LLMError
from app.llm.google_provider import GoogleProvider
from app.llm.openai_provider import OpenAICompatibleProvider, OpenAIProvider

PROVIDER_KINDS = ("openai", "anthropic", "google", "openai_compatible")
DEFAULT_TIMEOUT_S = 60.0
DEFAULT_MAX_RETRIES = 1


def secret_name(provider_id: str) -> str:
    return f"provider.{provider_id}.api_key"


def build_provider(
    kind: str,
    provider_id: str,
    api_key: str | None,
    base_url: str | None = None,
    settings: dict[str, Any] | None = None,
    http_client: httpx2.AsyncClient | None = None,
) -> LLMProvider:
    options = settings or {}
    timeout_s = float(options.get("timeout_s", DEFAULT_TIMEOUT_S))
    max_retries = int(options.get("max_retries", DEFAULT_MAX_RETRIES))
    if kind == "openai_compatible":
        return OpenAICompatibleProvider(
            provider_id, api_key, base_url or "", timeout_s, max_retries, http_client
        )
    if not api_key:
        raise LLMError("auth", provider_id)
    if kind == "openai":
        return OpenAIProvider(provider_id, api_key, base_url, timeout_s, max_retries, http_client)
    if kind == "anthropic":
        return AnthropicProvider(provider_id, api_key, base_url, timeout_s, max_retries, http_client)
    if kind == "google":
        return GoogleProvider(provider_id, api_key, base_url, timeout_s, max_retries, http_client)
    raise LLMError("unsupported", provider_id)
