"""Provider management: rows, keys (SecretStore only), connection tests, model lists
and the availability check that runs at startup and hourly (MVP_PHASE_SPECS Phase 2).

Never assume a model is available: a role's ``model_status`` becomes ``available``
only when the provider's own model list contains it.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

import structlog
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_iso
from app.core.errors import ApiError, not_found
from app.db.models import AuditEntry, ModelRole, Provider, WorkspaceProvider
from app.llm.errors import LLMError
from app.llm.factory import secret_name
from app.services.llm_registry import LLMRegistry
from app.services.usage import budgets

log = structlog.get_logger("jarvis.providers")

PROVIDER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
ROLES = (
    "main", "reasoning", "coding", "research", "fast",
    "summarization", "voice_stt", "voice_tts", "embedding", "vision", "client",
)  # fmt: skip


def validate_provider_id(provider_id: str) -> str:
    if not PROVIDER_ID_RE.fullmatch(provider_id):
        raise ApiError(422, "validation_error", "Provider id must match [a-z0-9][a-z0-9_-]{0,39}")
    return provider_id


async def get_provider(session: AsyncSession, provider_id: str) -> Provider:
    provider = await session.get(Provider, provider_id)
    if provider is None:
        raise not_found("Provider")
    return provider


def models_of(provider: Provider) -> list[dict[str, Any]]:
    return json.loads(provider.models_json) if provider.models_json else []


async def key_saved_at(session: AsyncSession, provider: Provider) -> str | None:
    """When the owner last saved this provider's key, from the Journal (D-65); None when the key
    was stored before the Journal recorded it. A connection check never changes it."""
    return await session.scalar(
        select(AuditEntry.ts)
        .where(AuditEntry.action == "secret.set", AuditEntry.target == provider.secret_ref)
        .order_by(AuditEntry.id.desc())
        .limit(1)
    )


async def provider_out(session: AsyncSession, registry: LLMRegistry, provider: Provider) -> dict[str, Any]:
    provider_budget = (await budgets(session, provider))[-1]
    key_set = registry.has_key(provider)
    return {
        "id": provider.id,
        "kind": provider.kind,
        "display_name": provider.display_name,
        "base_url": provider.base_url,
        "enabled": bool(provider.enabled),
        "is_default": bool(provider.is_default),
        "key_set": key_set,
        "key_saved_at": await key_saved_at(session, provider) if key_set else None,
        "settings": json.loads(provider.settings_json) if provider.settings_json else {},
        "pricing": json.loads(provider.pricing_json) if provider.pricing_json else {},
        "monthly_budget_usd": provider.monthly_budget_usd,
        "budget": provider_budget.as_dict(),
        "models": models_of(provider),
        "models_fetched_at": provider.models_fetched_at,
        "status": provider.status,
        "status_error": provider.status_error,
        "status_checked_at": provider.status_checked_at,
    }


async def set_default(session: AsyncSession, provider: Provider) -> None:
    await session.execute(update(Provider).where(Provider.id != provider.id).values(is_default=0))
    await session.flush()
    provider.is_default = 1


def new_provider(
    provider_id: str,
    kind: str,
    display_name: str,
    base_url: str | None,
    settings: dict[str, Any] | None,
    monthly_budget_usd: float | None,
) -> Provider:
    now = now_iso()
    return Provider(
        id=validate_provider_id(provider_id),
        kind=kind,
        display_name=display_name,
        base_url=base_url,
        secret_ref=secret_name(provider_id),
        enabled=1,
        is_default=0,
        settings_json=json.dumps(settings) if settings else None,
        pricing_json=None,
        monthly_budget_usd=monthly_budget_usd,
        models_json=None,
        models_fetched_at=None,
        status="unknown",
        status_error=None,
        status_checked_at=None,
        created_at=now,
        updated_at=now,
    )


async def test_connection(session: AsyncSession, registry: LLMRegistry, provider: Provider) -> dict[str, Any]:
    """List models as the connection test: proves the key and network without spending tokens.

    Commits the caller's transaction before the network call (F-10): every transaction holds
    SQLite's write lock (BEGIN IMMEDIATE), and a slow provider, e.g. right after waking from
    sleep with no Wi-Fi yet, must not block other writers past busy_timeout. The results are
    saved in a new short transaction when the caller commits."""
    started = time.perf_counter()
    await session.commit()
    try:
        adapter = registry.get(provider)
        models = await adapter.list_models()
    except LLMError as exc:
        _mark(provider, "error", exc.api_code)
        await refresh_role_status(session)
        return {
            "ok": False,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": {"code": exc.api_code, "message": exc.message},
        }
    provider.models_json = json.dumps([{"id": m.id, "display_name": m.display_name} for m in models])
    provider.models_fetched_at = now_iso()
    _mark(provider, "ok", None)
    await refresh_role_status(session)
    return {"ok": True, "latency_ms": int((time.perf_counter() - started) * 1000), "models": len(models)}


def _mark(provider: Provider, status: str, error: str | None) -> None:
    provider.status = status
    provider.status_error = error
    # Only the check's own time: "changed" is for the owner's edits (D-65).
    provider.status_checked_at = now_iso()


async def refresh_role_status(session: AsyncSession) -> None:
    """available: the provider's last model list contains the model; unavailable: the list
    was fetched and does not; unknown: no successful list yet or the provider is failing."""
    providers = {p.id: p for p in (await session.scalars(select(Provider))).all()}
    for role in (await session.scalars(select(ModelRole))).all():
        provider = providers.get(role.provider_id or "")
        status = "unknown"
        if provider is not None and role.model and provider.status == "ok" and provider.models_json:
            ids = {m["id"] for m in models_of(provider)}
            status = "available" if role.model in ids else "unavailable"
        if not provider or not provider.enabled:
            status = "unknown" if provider is None else "unavailable"
        role.model_status = status
        role.model_checked_at = now_iso()
    await session.flush()


# Errors that pass on their own (no network yet after waking from sleep, a provider outage):
# the background check tries again soon instead of showing a stale "Error" for an hour (F-6).
TRANSIENT_ERRORS: frozenset[str] = frozenset({"provider_unavailable", "provider_timeout", "rate_limited"})


async def check_all(session: AsyncSession, registry: LLMRegistry) -> bool:
    """Startup and hourly: test every enabled provider that has a key.

    Returns True when a provider failed for a reason that passes on its own (retry soon)."""
    transient = False
    for provider in (await session.scalars(select(Provider).where(Provider.enabled == 1))).all():
        if not registry.has_key(provider):
            _mark(provider, "error", "provider_not_configured")
            continue
        result = await test_connection(session, registry, provider)
        log.info("provider_check", provider=provider.id, ok=result["ok"])
        if not result["ok"] and result["error"]["code"] in TRANSIENT_ERRORS:
            transient = True
    await refresh_role_status(session)
    await session.commit()
    return transient


async def mark_answered(session: AsyncSession, provider: Provider) -> None:
    """A model just answered through this provider: it works, whatever the last check said (F-6)."""
    if provider.status == "ok":
        return
    _mark(provider, "ok", None)
    await refresh_role_status(session)


async def allowed_provider_ids(session: AsyncSession, workspace_id: str) -> set[str]:
    rows = await session.scalars(
        select(WorkspaceProvider.provider_id).where(WorkspaceProvider.workspace_id == workspace_id)
    )
    return set(rows.all())


async def detach_provider(session: AsyncSession, provider_id: str) -> None:
    """Roles pointing at a deleted provider become unassigned (never silently re-pointed)."""
    roles = (
        await session.scalars(
            select(ModelRole).where(
                or_(ModelRole.provider_id == provider_id, ModelRole.fallback_provider_id == provider_id)
            )
        )
    ).all()
    for role in roles:
        if role.provider_id == provider_id:
            role.provider_id = None
            role.model = None
            role.model_status = "unknown"
        if role.fallback_provider_id == provider_id:
            role.fallback_provider_id = None
            role.fallback_model = None
        role.updated_at = now_iso()
