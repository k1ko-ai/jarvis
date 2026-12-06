"""Backups (API_SPECIFICATION §15, BACKUP_AND_RECOVERY.md, D-17).

The backup password is write-only: it is set (with the PIN) and never returned. Restoring
needs the PIN and is applied at the next start, in safe mode.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.errors import ApiError
from app.ops import backup
from app.security.auth import verify_pin
from app.security.deps import Auth, AuthContext, DbDep, RuntimeDep
from app.services import audit
from app.services import backups as backup_service
from app.services.settings import get_user

router = APIRouter(prefix="/backups", tags=["backups"])

_STATUS = {
    "not_found": 404,
    "backup_password_not_set": 409,
    "backup_busy": 409,
    "backup_wrong_password": 422,
    "backup_invalid": 422,
    "backup_corrupt": 422,
}


class PasswordIn(BaseModel):
    password: str = Field(min_length=backup.MIN_PASSWORD_LENGTH, max_length=200)
    pin: str = Field(min_length=4, max_length=12)


class VerifyIn(BaseModel):
    # Optional: check a file against another password (e.g. a backup from another computer).
    password: str | None = Field(default=None, min_length=1, max_length=200)


class PinIn(BaseModel):
    pin: str = Field(min_length=4, max_length=12)


def _error(exc: backup.BackupError) -> ApiError:
    return ApiError(_STATUS.get(exc.code, 422), exc.code, exc.message)


async def _check_pin(runtime: Any, db: DbDep, ctx: AuthContext, pin: str, action: str) -> None:
    device_id = ctx.session.device_id
    retry_after = runtime.pin_throttle.retry_after(device_id)
    if retry_after > 0:
        raise ApiError(
            429, "rate_limited", "Too many wrong PIN attempts", {"retry_after_s": round(retry_after)}
        )
    user = await get_user(db)
    if user.pin_hash is None or not verify_pin(user.pin_hash, pin):
        runtime.pin_throttle.failure(device_id)
        await audit.append(db, action, decision="deny", data={"device_id": device_id})
        await db.commit()
        raise ApiError(401, "invalid_pin", "Wrong PIN")
    runtime.pin_throttle.success(device_id)


@router.get("")
async def list_backups(_ctx: Auth, runtime: RuntimeDep) -> dict[str, Any]:
    return await asyncio.to_thread(backup_service.status, runtime)


@router.put("/password")
async def set_password(body: PasswordIn, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    """Write-only. Changing it affects new backups only: older files keep their old password."""
    await _check_pin(runtime, db, ctx, body.pin, "backup.password")
    if not getattr(runtime.secrets, "writable", True):
        raise ApiError(409, "secret_store_read_only", "The secret store on this computer is read-only")
    replaced = backup_service.password_set(runtime.secrets)
    runtime.secrets.set(backup.PASSWORD_SECRET, body.password)
    await audit.append(db, "backup.password", data={"device_id": ctx.session.device_id, "replaced": replaced})
    await db.commit()
    return {"password_set": True}


@router.post("", status_code=201)
async def create_backup(_ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    try:
        item = await backup_service.create_now(runtime, "manual", db)
    except backup.BackupError as exc:
        raise _error(exc) from None
    return item.out()


@router.post("/{backup_id}/verify")
async def verify_backup(backup_id: str, body: VerifyIn, _ctx: Auth, runtime: RuntimeDep) -> dict[str, Any]:
    try:
        path = backup.resolve(backup_service.backups_dir(runtime.settings), backup_id)
        password = body.password or backup_service._password(runtime.secrets)
        item = await asyncio.to_thread(backup.verify, path, password)
    except backup.BackupError as exc:
        raise _error(exc) from None
    return item.out()


@router.post("/{backup_id}/restore", status_code=202)
async def restore_backup(
    backup_id: str, body: PinIn, ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    """Checks the PIN, the password and the file now; the restore itself runs at the next start."""
    await _check_pin(runtime, db, ctx, body.pin, "backup.restore_request")
    try:
        path = backup.resolve(backup_service.backups_dir(runtime.settings), backup_id)
        await asyncio.to_thread(backup.verify, path, backup_service._password(runtime.secrets))
    except backup.BackupError as exc:
        raise _error(exc) from None
    backup.stage_restore(runtime.settings.data_dir, backup_id, ctx.session.device_id)
    await audit.append(
        db, "backup.restore_request", target=backup_id, data={"device_id": ctx.session.device_id}
    )
    await db.commit()
    return {"restart_required": True, "pending_restore": backup.pending_restore(runtime.settings.data_dir)}


@router.delete("/restore")
async def cancel_restore(ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cancelled = backup.cancel_restore(runtime.settings.data_dir)
    if cancelled:
        await audit.append(db, "backup.restore_cancel", data={"device_id": ctx.session.device_id})
        await db.commit()
    return {"cancelled": cancelled}
