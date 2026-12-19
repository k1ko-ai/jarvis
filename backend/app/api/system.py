"""System status and Emergency Stop."""

from __future__ import annotations

import time

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import __version__
from app.core.errors import ApiError
from app.security.auth import verify_pin
from app.security.deps import Auth, DbDep, RuntimeDep
from app.services import audit, jarvis_map
from app.services import system as system_service
from app.services.settings import get_user

router = APIRouter(prefix="/system", tags=["system"])


class ResumeIn(BaseModel):
    pin: str = Field(min_length=1, max_length=12)


def status_payload(runtime: RuntimeDep) -> dict[str, object]:
    return {
        "status": "stopped" if runtime.kill_switch_active else "idle",
        "kill_switch": {"active": runtime.kill_switch_active, "since": runtime.kill_switch_since},
        "active_runs": runtime.runs.active,
        "version": __version__,
        "uptime_s": int(time.monotonic() - runtime.started),
    }


@router.get("/status")
async def status(_ctx: Auth, runtime: RuntimeDep) -> dict[str, object]:
    return status_payload(runtime)


@router.get("/map")
async def jarvis_map_view(_ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, object]:
    """«Карта JARVIS» (D-51): services, their state and limits; no keys, addresses or texts."""
    return await jarvis_map.build(db, runtime)


@router.post("/kill")
async def kill(ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, object]:
    cancelled = await system_service.activate(runtime, db, ctx.device_id)
    return {**status_payload(runtime), "cancelled_runs": cancelled}


@router.post("/resume")
async def resume(body: ResumeIn, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, object]:
    retry_after = runtime.pin_throttle.retry_after(ctx.device_id)
    if retry_after > 0:
        raise ApiError(
            429, "rate_limited", "Too many wrong PIN attempts", {"retry_after_s": round(retry_after)}
        )
    user = await get_user(db)
    if user.pin_hash is None or not verify_pin(user.pin_hash, body.pin):
        runtime.pin_throttle.failure(ctx.device_id)
        await audit.append(db, "kill_switch.off", decision="deny", data={"device_id": ctx.device_id})
        await db.commit()
        raise ApiError(401, "invalid_pin", "Wrong PIN")
    runtime.pin_throttle.success(ctx.device_id)
    await system_service.deactivate(runtime, db, ctx.device_id)
    return status_payload(runtime)
