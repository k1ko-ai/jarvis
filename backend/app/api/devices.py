"""Paired devices: list, rename, revoke (revoke drops sessions and WebSockets at once), and
"Add device" (Phase 3M): a single-use pairing code for a QR, valid 5 minutes, PIN required."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.clock import now_iso
from app.core.errors import not_found
from app.db.models import Device
from app.security.deps import Auth, DbDep, RuntimeDep
from app.security.pin import check_pin
from app.services import audit

router = APIRouter(prefix="/devices", tags=["devices"])


class DeviceRename(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class PairingIn(BaseModel):
    pin: str = Field(min_length=4, max_length=12)


def _out(device: Device, current_id: str) -> dict[str, object]:
    return {
        "id": device.id,
        "name": device.name,
        "created_at": device.created_at,
        "last_seen_at": device.last_seen_at,
        "revoked_at": device.revoked_at,
        "current": device.id == current_id,
    }


@router.get("")
async def list_devices(ctx: Auth, db: DbDep) -> dict[str, object]:
    devices = (await db.scalars(select(Device).order_by(Device.created_at))).all()
    return {"items": [_out(d, ctx.device_id) for d in devices]}


@router.post("/pairing", status_code=201)
async def start_pairing(body: PairingIn, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, object]:
    """A new code cancels the previous one; the code itself is never stored or logged."""
    await check_pin(runtime, db, ctx, body.pin, "device.pairing")
    code = runtime.pairing_codes.issue()
    await audit.append(db, "device.pairing", decision="allow", data={"by_device": ctx.device_id})
    await db.commit()
    return {
        "code": code,
        "url": f"{runtime.settings.pairing_url_base()}/#pair={code}",
        "expires_in_s": int(runtime.pairing_codes.ttl_s),
        "remote_access": "tailnet" if runtime.settings.tailnet_host else "off",
    }


@router.delete("/pairing", status_code=204)
async def cancel_pairing(_ctx: Auth, runtime: RuntimeDep) -> None:
    runtime.pairing_codes.cancel()


@router.patch("/{device_id}")
async def rename_device(device_id: str, body: DeviceRename, ctx: Auth, db: DbDep) -> dict[str, object]:
    device = await db.get(Device, device_id)
    if device is None:
        raise not_found("Device")
    old = device.name
    device.name = body.name.strip()
    await audit.append(db, "device.rename", target=device_id, data={"from": old, "to": device.name})
    await db.commit()
    return _out(device, ctx.device_id)


@router.post("/{device_id}/revoke")
async def revoke_device(device_id: str, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, object]:
    device = await db.get(Device, device_id)
    if device is None:
        raise not_found("Device")
    # Cut access in memory first so it takes effect even if the write is slow.
    tokens = runtime.sessions.revoke_device(device_id)
    closed = await runtime.hub.close_where(device_id=device_id)
    if device.revoked_at is None:
        device.revoked_at = now_iso()
        await audit.append(
            db,
            "device.revoke",
            target=device_id,
            data={"by_device": ctx.device_id, "sessions": len(tokens), "sockets": closed},
        )
        await db.commit()
    return _out(device, ctx.device_id)
