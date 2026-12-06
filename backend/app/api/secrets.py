"""Secrets by name only: values go in, never come out (SECURITY_ARCHITECTURE)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.errors import ApiError, not_found
from app.platform.secrets import RESERVED_NAMES, validate_name
from app.security.deps import Auth, DbDep, RuntimeDep
from app.services import audit

router = APIRouter(prefix="/secrets", tags=["secrets"])


class SecretIn(BaseModel):
    value: str = Field(min_length=1, max_length=8192)


@router.get("")
async def list_secrets(_ctx: Auth, runtime: RuntimeDep) -> dict[str, object]:
    store = runtime.secrets
    return {
        "backend": store.backend,
        "writable": store.writable,
        # JARVIS's own secrets (memory key, backup password) are managed elsewhere and not listed.
        "items": [{"name": name, "set": True} for name in store.names() if name not in RESERVED_NAMES],
    }


def _not_reserved(name: str) -> None:
    validate_name(name)
    if name in RESERVED_NAMES:
        raise ApiError(
            409, "reserved_secret", f"The secret {name!r} is managed by JARVIS and cannot be changed here"
        )


@router.put("/{name}", status_code=204)
async def put_secret(name: str, body: SecretIn, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> None:
    _not_reserved(name)
    runtime.secrets.set(name, body.value)
    await audit.append(db, "secret.set", target=name, data={"device_id": ctx.device_id})
    await db.commit()


@router.delete("/{name}", status_code=204)
async def delete_secret(name: str, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> None:
    _not_reserved(name)
    if not runtime.secrets.delete(name):
        raise not_found("Secret")
    await audit.append(db, "secret.delete", target=name, data={"device_id": ctx.device_id})
    await db.commit()
