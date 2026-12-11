"""Auth endpoints: bootstrap (launch or pairing code → device token), session, PIN, unlock, lock."""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.core.clock import new_id, now_iso
from app.core.errors import ApiError
from app.db.models import Device
from app.security.auth import hash_pin, hash_token, new_token, verify_pin
from app.security.deps import AnyAuth, DbDep, RuntimeDep, UnlockedAuth
from app.services import audit
from app.services.settings import get_user, get_value

router = APIRouter(prefix="/auth", tags=["auth"])

PIN_RE = re.compile(r"^\d{4,12}$")
Pin = Annotated[str, Field(min_length=4, max_length=12)]


def _check_pin_format(pin: str) -> str:
    if not PIN_RE.fullmatch(pin):
        raise ValueError("PIN must be 4 to 12 digits")
    return pin


class BootstrapIn(BaseModel):
    code: str = Field(min_length=8, max_length=128)
    device_name: str = Field(default="Browser", min_length=1, max_length=64)


class BootstrapOut(BaseModel):
    device_id: str
    device_token: str


class SessionIn(BaseModel):
    device_token: str = Field(min_length=16, max_length=256)
    pin: str | None = Field(default=None, max_length=12)


class SessionOut(BaseModel):
    session_token: str
    device_id: str
    pin_set: bool
    expires_in_s: int
    auto_lock_minutes: int


class PinIn(BaseModel):
    pin: Pin


class PinChangeIn(BaseModel):
    old_pin: str | None = Field(default=None, max_length=12)
    new_pin: Pin

    _fmt = field_validator("new_pin")(_check_pin_format)


@router.post("/bootstrap", status_code=201)
async def bootstrap(body: BootstrapIn, runtime: RuntimeDep, db: DbDep) -> BootstrapOut:
    if runtime.launch_codes.consume(body.code):
        via = "launch_link"
    elif runtime.pairing_codes.consume(body.code):
        via = "pairing"
    else:
        await audit.append(db, "auth.bootstrap", decision="deny", data={"reason": "invalid_launch_code"})
        await db.commit()
        raise ApiError(401, "invalid_launch_code", "Launch code is invalid, used or expired")
    token = new_token()
    device = Device(
        id=new_id(),
        name=body.device_name.strip(),
        token_hash=hash_token(token),
        created_at=now_iso(),
        last_seen_at=now_iso(),
        revoked_at=None,
    )
    db.add(device)
    await audit.append(
        db,
        "auth.bootstrap",
        target=device.id,
        decision="allow",
        data={"device_name": device.name, "via": via},
    )
    await db.commit()
    return BootstrapOut(device_id=device.id, device_token=token)


@router.post("/session")
async def create_session(body: SessionIn, runtime: RuntimeDep, db: DbDep) -> SessionOut:
    device = await db.scalar(select(Device).where(Device.token_hash == hash_token(body.device_token)))
    if device is None or device.revoked_at is not None:
        raise ApiError(401, "unauthorized", "Device is not registered or was revoked")
    user = await get_user(db)
    if user.pin_hash is not None:
        retry_after = runtime.pin_throttle.retry_after(device.id)
        if retry_after > 0:
            raise ApiError(
                429, "rate_limited", "Too many wrong PIN attempts", {"retry_after_s": round(retry_after)}
            )
        if not body.pin:
            raise ApiError(401, "pin_required", "PIN is required")
        if not verify_pin(user.pin_hash, body.pin):
            runtime.pin_throttle.failure(device.id)
            await audit.append(
                db, "auth.session", target=device.id, decision="deny", data={"reason": "wrong_pin"}
            )
            await db.commit()
            raise ApiError(401, "invalid_pin", "Wrong PIN")
        runtime.pin_throttle.success(device.id)
    token = runtime.sessions.create(device.id)
    device.last_seen_at = now_iso()
    await audit.append(db, "auth.session", target=device.id, decision="allow")
    await db.commit()
    return SessionOut(
        session_token=token,
        device_id=device.id,
        pin_set=user.pin_hash is not None,
        expires_in_s=int(runtime.sessions.ttl_s),
        auto_lock_minutes=runtime.auto_lock_minutes,
    )


@router.post("/unlock")
async def unlock(body: PinIn, ctx: AnyAuth, runtime: RuntimeDep, db: DbDep) -> dict[str, bool]:
    user = await get_user(db)
    if user.pin_hash is None:
        raise ApiError(403, "pin_required", "Set a PIN first")
    retry_after = runtime.pin_throttle.retry_after(ctx.device_id)
    if retry_after > 0:
        raise ApiError(
            429, "rate_limited", "Too many wrong PIN attempts", {"retry_after_s": round(retry_after)}
        )
    if not verify_pin(user.pin_hash, body.pin):
        runtime.pin_throttle.failure(ctx.device_id)
        await audit.append(db, "auth.unlock", target=ctx.device_id, decision="deny")
        await db.commit()
        raise ApiError(401, "invalid_pin", "Wrong PIN")
    runtime.pin_throttle.success(ctx.device_id)
    ctx.session.locked = False
    runtime.sessions.touch(ctx.session)
    await audit.append(db, "auth.unlock", target=ctx.device_id, decision="allow")
    await db.commit()
    return {"ok": True}


@router.post("/lock")
async def lock(ctx: AnyAuth) -> dict[str, bool]:
    ctx.session.locked = True
    return {"ok": True}


@router.post("/pin")
async def set_pin(body: PinChangeIn, ctx: UnlockedAuth, runtime: RuntimeDep, db: DbDep) -> dict[str, bool]:
    user = await get_user(db)
    if user.pin_hash is not None:
        retry_after = runtime.pin_throttle.retry_after(ctx.device_id)
        if retry_after > 0:
            raise ApiError(
                429, "rate_limited", "Too many wrong PIN attempts", {"retry_after_s": round(retry_after)}
            )
        if not body.old_pin or not verify_pin(user.pin_hash, body.old_pin):
            runtime.pin_throttle.failure(ctx.device_id)
            raise ApiError(401, "invalid_pin", "Current PIN is wrong")
        runtime.pin_throttle.success(ctx.device_id)
    action = "auth.pin_change" if user.pin_hash else "auth.pin_set"
    user.pin_hash = hash_pin(body.new_pin)
    await audit.append(db, action, target=ctx.device_id)
    await db.commit()
    return {"ok": True}


@router.get("/me")
async def me(ctx: UnlockedAuth, db: DbDep) -> dict[str, object]:
    device = await db.get(Device, ctx.device_id)
    return {
        "device_id": ctx.device_id,
        "device_name": device.name if device else None,
        "pin_set": ctx.pin_set,
        "auto_lock_minutes": await get_value(db, "ui.auto_lock_minutes"),
    }
