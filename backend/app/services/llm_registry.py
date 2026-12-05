"""Live adapter instances per provider, built from DB rows plus SecretStore keys.

Changing a provider's key, URL or settings invalidates its instance, so the next
call uses the new configuration without a restart (Phase 2 acceptance 7).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from app.db.models import Provider
from app.llm.base import LLMProvider
from app.llm.errors import LLMError
from app.llm.factory import build_provider
from app.platform.secrets import SecretStore

ProviderFactory = Callable[..., LLMProvider]


class LLMRegistry:
    def __init__(self, secrets: SecretStore, factory: ProviderFactory = build_provider) -> None:
        self._secrets = secrets
        self._factory = factory
        self._instances: dict[str, tuple[str, LLMProvider]] = {}

    def has_key(self, provider: Provider) -> bool:
        return provider.kind == "openai_compatible" or bool(self._secrets.get(provider.secret_ref))

    @staticmethod
    def _fingerprint(provider: Provider, key: str | None) -> str:
        material = json.dumps(
            [
                provider.kind,
                provider.base_url,
                provider.settings_json,
                hashlib.sha256((key or "").encode()).hexdigest(),
            ]
        )
        return hashlib.sha256(material.encode()).hexdigest()

    def get(self, provider: Provider) -> LLMProvider:
        key = self._secrets.get(provider.secret_ref)
        if not key and provider.kind != "openai_compatible":
            raise LLMError("auth", provider.id)
        fingerprint = self._fingerprint(provider, key)
        cached = self._instances.get(provider.id)
        if cached and cached[0] == fingerprint:
            return cached[1]
        settings: dict[str, Any] = json.loads(provider.settings_json) if provider.settings_json else {}
        instance = self._factory(
            kind=provider.kind,
            provider_id=provider.id,
            api_key=key,
            base_url=provider.base_url,
            settings=settings,
        )
        self._instances[provider.id] = (fingerprint, instance)
        return instance

    async def invalidate(self, provider_id: str) -> None:
        cached = self._instances.pop(provider_id, None)
        if cached:
            await cached[1].aclose()

    async def close(self) -> None:
        for provider_id in list(self._instances):
            await self.invalidate(provider_id)
