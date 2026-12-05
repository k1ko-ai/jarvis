"""AI providers, model roles, PII allow-lists, usage and budgets (API_SPECIFICATION §3, D-10).

API keys go in once and never come out: not in responses, logs, audit, WS or the DB.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.profiles import CURRENT_PHASE, is_available
from app.core.clock import now_iso
from app.core.errors import ApiError, not_found
from app.db.models import AgentProfile, ModelRole, Provider, Workspace, WorkspaceProvider
from app.security.deps import Auth, DbDep, RuntimeDep
from app.services import audit
from app.services import providers as svc
from app.services import usage as usage_svc
from app.services.settings import get_value, set_value

router = APIRouter(tags=["providers"])

Kind = Literal["openai", "anthropic", "google", "openai_compatible"]
Policy = Literal["never", "ask", "auto"]
ApiKey = Annotated[str, Field(min_length=8, max_length=4096)]
BaseUrl = Annotated[str, Field(min_length=8, max_length=300, pattern=r"^https?://")]


class PriceIn(BaseModel):
    in_per_mtok: float = Field(ge=0, le=10_000)
    out_per_mtok: float = Field(ge=0, le=10_000)


class ProviderSettings(BaseModel):
    timeout_s: float = Field(default=60, ge=5, le=600)
    max_retries: int = Field(default=1, ge=0, le=5)


class ProviderIn(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    kind: Kind
    display_name: str = Field(min_length=1, max_length=80)
    base_url: BaseUrl | None = None
    api_key: ApiKey | None = None
    settings: ProviderSettings | None = None
    monthly_budget_usd: float | None = Field(default=None, ge=0, le=100_000)

    @field_validator("api_key")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if value else value


class ProviderPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    base_url: BaseUrl | None = None
    enabled: bool | None = None
    is_default: bool | None = None
    settings: ProviderSettings | None = None
    pricing: dict[str, PriceIn] | None = None
    monthly_budget_usd: float | None = Field(default=None, ge=0, le=100_000)


class KeyIn(BaseModel):
    api_key: ApiKey


class RoleIn(BaseModel):
    provider_id: str | None = None
    model: str | None = Field(default=None, max_length=200)
    params: dict[str, Any] | None = None
    fallback_provider_id: str | None = None
    fallback_model: str | None = Field(default=None, max_length=200)
    fallback_policy: Policy = "ask"


class AllowedIn(BaseModel):
    provider_ids: list[str] = Field(max_length=50)


class BudgetIn(BaseModel):
    monthly_budget_usd: float | None = Field(default=None, ge=0, le=100_000)


# ---------------------------------------------------------------- providers


@router.get("/providers")
async def list_providers(_ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    rows = (await db.scalars(select(Provider).order_by(Provider.created_at))).all()
    return {"items": [await svc.provider_out(db, runtime.llm, p) for p in rows]}


@router.post("/providers", status_code=201)
async def create_provider(body: ProviderIn, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    if await db.get(Provider, body.id) is not None:
        raise ApiError(409, "conflict", "A provider with this id already exists")
    if body.kind == "openai_compatible" and not body.base_url:
        raise ApiError(422, "validation_error", "base_url is required for an OpenAI-compatible provider")
    provider = svc.new_provider(
        body.id,
        body.kind,
        body.display_name.strip(),
        body.base_url,
        body.settings.model_dump() if body.settings else None,
        body.monthly_budget_usd,
    )
    if body.api_key:
        runtime.secrets.set(provider.secret_ref, body.api_key)  # before the row: a read-only store fails here
        await audit.append(db, "secret.set", target=provider.secret_ref, data={"device_id": ctx.device_id})
    db.add(provider)
    if not (await db.scalars(select(Provider.id).where(Provider.is_default == 1))).first():
        provider.is_default = 1
    await db.flush()
    await audit.append(
        db, "provider.create", target=provider.id, data={"kind": provider.kind, "device_id": ctx.device_id}
    )
    await db.commit()
    return await svc.provider_out(db, runtime.llm, provider)


@router.patch("/providers/{provider_id}")
async def update_provider(
    provider_id: str, body: ProviderPatch, ctx: Auth, db: DbDep, runtime: RuntimeDep
) -> dict[str, Any]:
    provider = await svc.get_provider(db, provider_id)
    changes = body.model_dump(exclude_unset=True)
    if "display_name" in changes and body.display_name:
        provider.display_name = body.display_name.strip()
    if "base_url" in changes:
        if provider.kind == "openai_compatible" and not body.base_url:
            raise ApiError(422, "validation_error", "base_url is required for an OpenAI-compatible provider")
        provider.base_url = body.base_url
    if "enabled" in changes and body.enabled is not None:
        provider.enabled = int(body.enabled)
        provider.status = "unknown" if body.enabled else "disabled"
    if body.is_default:
        await svc.set_default(db, provider)
    if "settings" in changes:
        provider.settings_json = json.dumps(body.settings.model_dump()) if body.settings else None
    if "pricing" in changes:
        provider.pricing_json = (
            json.dumps({m: p.model_dump() for m, p in (body.pricing or {}).items()}) if body.pricing else None
        )
    if "monthly_budget_usd" in changes:
        provider.monthly_budget_usd = body.monthly_budget_usd
    provider.updated_at = now_iso()
    await runtime.llm.invalidate(provider.id)
    await svc.refresh_role_status(db)
    await audit.append(
        db,
        "provider.update",
        target=provider.id,
        data={"fields": sorted(changes), "device_id": ctx.device_id},
    )
    await db.commit()
    return await svc.provider_out(db, runtime.llm, provider)


@router.delete("/providers/{provider_id}", status_code=204)
async def delete_provider(provider_id: str, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> None:
    provider = await svc.get_provider(db, provider_id)
    await svc.detach_provider(db, provider.id)
    await db.execute(delete(WorkspaceProvider).where(WorkspaceProvider.provider_id == provider.id))
    await db.delete(provider)
    if runtime.secrets.writable and runtime.secrets.delete(provider.secret_ref):
        await audit.append(db, "secret.delete", target=provider.secret_ref, data={"device_id": ctx.device_id})
    await runtime.llm.invalidate(provider.id)
    await audit.append(db, "provider.delete", target=provider.id, data={"device_id": ctx.device_id})
    await db.commit()


@router.put("/providers/{provider_id}/key", status_code=204)
async def put_key(provider_id: str, body: KeyIn, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> None:
    provider = await svc.get_provider(db, provider_id)
    runtime.secrets.set(provider.secret_ref, body.api_key.strip())
    await runtime.llm.invalidate(provider.id)
    provider.status = "unknown"
    provider.updated_at = now_iso()
    await audit.append(db, "secret.set", target=provider.secret_ref, data={"device_id": ctx.device_id})
    await db.commit()


@router.delete("/providers/{provider_id}/key", status_code=204)
async def delete_key(provider_id: str, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> None:
    provider = await svc.get_provider(db, provider_id)
    if not runtime.secrets.delete(provider.secret_ref):
        raise not_found("Key")
    await runtime.llm.invalidate(provider.id)
    provider.status = "unknown"
    await audit.append(db, "secret.delete", target=provider.secret_ref, data={"device_id": ctx.device_id})
    await db.commit()


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    provider = await svc.get_provider(db, provider_id)
    result = await svc.test_connection(db, runtime.llm, provider)
    await audit.append(
        db, "provider.test", target=provider.id, data={"ok": result["ok"], "device_id": ctx.device_id}
    )
    await db.commit()
    return result


@router.get("/providers/{provider_id}/models")
async def provider_models(
    provider_id: str, _ctx: Auth, db: DbDep, runtime: RuntimeDep, refresh: bool = False
) -> dict[str, Any]:
    provider = await svc.get_provider(db, provider_id)
    if refresh or not provider.models_json:
        result = await svc.test_connection(db, runtime.llm, provider)
        await db.commit()
        if not result["ok"]:
            error = result["error"]
            raise ApiError(502, error["code"], error["message"])
    return {"items": svc.models_of(provider), "fetched_at": provider.models_fetched_at}


@router.get("/providers/status")
async def providers_status(_ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    """Dashboard widget: providers, roles with model availability, budgets."""
    providers = (await db.scalars(select(Provider).order_by(Provider.created_at))).all()
    roles = (await db.scalars(select(ModelRole))).all()
    return {
        "providers": [
            {
                "id": p.id,
                "display_name": p.display_name,
                "status": p.status,
                "status_error": p.status_error,
                "checked_at": p.status_checked_at,
                "key_set": runtime.llm.has_key(p),
                "enabled": bool(p.enabled),
            }
            for p in providers
        ],
        "roles": [_role_out(r) for r in sorted(roles, key=lambda r: svc.ROLES.index(r.role))],
        "budgets": [b.as_dict() for b in await usage_svc.budgets(db, None)],
    }


# ---------------------------------------------------------------- roles


def _role_out(role: ModelRole) -> dict[str, Any]:
    return {
        "role": role.role,
        "provider_id": role.provider_id,
        "model": role.model,
        "params": json.loads(role.params_json) if role.params_json else {},
        "fallback_provider_id": role.fallback_provider_id,
        "fallback_model": role.fallback_model,
        "fallback_policy": role.fallback_policy,
        "model_status": role.model_status,
        "model_checked_at": role.model_checked_at,
    }


@router.get("/model-roles")
async def get_roles(_ctx: Auth, db: DbDep) -> dict[str, Any]:
    roles = (await db.scalars(select(ModelRole))).all()
    return {"items": [_role_out(r) for r in sorted(roles, key=lambda r: svc.ROLES.index(r.role))]}


async def _check_pair(db: AsyncSession, provider_id: str | None, model: str | None, what: str) -> None:
    if (provider_id is None) != (not model):
        raise ApiError(422, "validation_error", f"{what}: give both provider and model, or neither")
    if provider_id is not None:
        await svc.get_provider(db, provider_id)


@router.put("/model-roles")
async def put_roles(body: dict[str, RoleIn], ctx: Auth, db: DbDep) -> dict[str, Any]:
    """Applies from the next call: roles are read per run, no restart needed."""
    for role_name, role_in in body.items():
        role = await db.get(ModelRole, role_name)
        if role is None:
            raise ApiError(422, "validation_error", f"Unknown role {role_name!r}")
        await _check_pair(db, role_in.provider_id, role_in.model, role_name)
        await _check_pair(db, role_in.fallback_provider_id, role_in.fallback_model, f"{role_name} fallback")
        role.provider_id = role_in.provider_id
        role.model = role_in.model.strip() if role_in.model else None
        role.params_json = json.dumps(role_in.params) if role_in.params else None
        role.fallback_provider_id = role_in.fallback_provider_id
        role.fallback_model = role_in.fallback_model.strip() if role_in.fallback_model else None
        role.fallback_policy = role_in.fallback_policy
        role.updated_at = now_iso()
    await svc.refresh_role_status(db)
    await audit.append(
        db,
        "model_roles.update",
        data={
            "roles": {
                name: {"provider": r.provider_id, "model": r.model, "policy": r.fallback_policy}
                for name, r in body.items()
            },
            "device_id": ctx.device_id,
        },
    )
    await db.commit()
    return await get_roles(ctx, db)


# ---------------------------------------------------------------- PII allow-list


@router.get("/workspaces/{workspace_id}/providers")
async def get_allowed(workspace_id: str, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    workspace = await db.get(Workspace, workspace_id)
    if workspace is None:
        raise not_found("Workspace")
    return {
        "contains_client_pii": bool(workspace.contains_client_pii),
        "provider_ids": sorted(await svc.allowed_provider_ids(db, workspace_id)),
    }


@router.put("/workspaces/{workspace_id}/providers")
async def put_allowed(workspace_id: str, body: AllowedIn, ctx: Auth, db: DbDep) -> dict[str, Any]:
    workspace = await db.get(Workspace, workspace_id)
    if workspace is None:
        raise not_found("Workspace")
    for provider_id in body.provider_ids:
        await svc.get_provider(db, provider_id)
    await db.execute(delete(WorkspaceProvider).where(WorkspaceProvider.workspace_id == workspace_id))
    for provider_id in sorted(set(body.provider_ids)):
        db.add(WorkspaceProvider(workspace_id=workspace_id, provider_id=provider_id))
    await audit.append(
        db,
        "workspace.providers",
        target=workspace_id,
        data={"provider_ids": sorted(set(body.provider_ids)), "device_id": ctx.device_id},
    )
    await db.commit()
    return await get_allowed(workspace_id, ctx, db)


# ---------------------------------------------------------------- usage and budget


@router.get("/usage")
async def get_usage(
    _ctx: Auth,
    db: DbDep,
    period: Annotated[Literal["day", "month"], Query()] = "month",
    group_by: Annotated[Literal["provider", "model", "role", "workspace"], Query()] = "provider",
) -> dict[str, Any]:
    return {
        "period": period,
        "group_by": group_by,
        "items": await usage_svc.summary(db, period, group_by),
        "budgets": [b.as_dict() for b in await usage_svc.budgets(db, None)],
    }


@router.get("/usage/budget")
async def get_budget(_ctx: Auth, db: DbDep) -> dict[str, Any]:
    return {"monthly_budget_usd": await get_value(db, usage_svc.GLOBAL_BUDGET_KEY)}


@router.put("/usage/budget")
async def put_budget(body: BudgetIn, ctx: Auth, db: DbDep) -> dict[str, Any]:
    await set_value(db, usage_svc.GLOBAL_BUDGET_KEY, body.monthly_budget_usd)
    await audit.append(
        db, "settings.update", target=usage_svc.GLOBAL_BUDGET_KEY, data={"value": body.monthly_budget_usd}
    )
    await db.commit()
    return {"monthly_budget_usd": body.monthly_budget_usd}


# ---------------------------------------------------------------- agents


@router.get("/agents")
async def list_agents(_ctx: Auth, db: DbDep) -> dict[str, Any]:
    profiles = (await db.scalars(select(AgentProfile).order_by(AgentProfile.available_from_phase))).all()
    return {
        "current_phase": CURRENT_PHASE,
        "items": [
            {
                "id": p.id,
                "display_name": p.display_name,
                "model_role": p.model_role,
                "allowed_tools": json.loads(p.allowed_tools_json),
                "max_level": p.max_level,
                "available": is_available(p),
                "available_from_phase": p.available_from_phase,
                "instructions_version": p.instructions_version,
            }
            for p in profiles
        ],
    }
