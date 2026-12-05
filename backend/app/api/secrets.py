"""Secrets by name only: values go in, never come out (SECURITY_ARCHITECTURE)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.errors import not_found
from app.platform.secrets import validate_name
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
        "items": [{"name": name, "set": True} for name in store.names()],
    }


@router.put("/{name}", status_code=204)
async def put_secret(name: str, body: SecretIn, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> None:
    validate_name(name)
    runtime.secrets.set(name, body.value)
    await audit.append(db, "secret.set", target=name, data={"device_id": ctx.device_id})
    await db.commit()


@router.delete("/{name}", status_code=204)
async def delete_secret(name: str, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> None:
    validate_name(name)
    if not runtime.secrets.delete(name):
        raise not_found("Secret")
    await audit.append(db, "secret.delete", target=name, data={"device_id": ctx.device_id})
    await db.commit()
