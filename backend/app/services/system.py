"""Emergency Stop: cancel in-flight runs, broadcast, block new runs until resumed with the PIN."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_iso
from app.runtime import Runtime
from app.services import audit
from app.services.settings import get_value, set_value


async def load_kill_switch(runtime: Runtime, session: AsyncSession) -> None:
    state = await get_value(session, "system.kill_switch") or {}
    runtime.kill_switch_active = bool(state.get("active"))
    runtime.kill_switch_since = state.get("since")
    runtime.runs.blocked = runtime.kill_switch_active


async def activate(runtime: Runtime, session: AsyncSession, device_id: str) -> int:
    # In-memory effects first: they must not wait for the database.
    runtime.kill_switch_active = True
    runtime.runs.blocked = True
    cancelled = runtime.runs.cancel_all()
    runtime.kill_switch_since = runtime.kill_switch_since or now_iso()
    await runtime.hub.broadcast({"type": "system.kill_switch", "active": True})
    await set_value(session, "system.kill_switch", {"active": True, "since": runtime.kill_switch_since})
    await audit.append(session, "kill_switch.on", data={"device_id": device_id, "cancelled_runs": cancelled})
    await session.commit()
    return cancelled


async def deactivate(runtime: Runtime, session: AsyncSession, device_id: str) -> None:
    await set_value(session, "system.kill_switch", {"active": False, "since": None})
    await audit.append(session, "kill_switch.off", data={"device_id": device_id})
    await session.commit()
    runtime.kill_switch_active = False
    runtime.kill_switch_since = None
    runtime.runs.blocked = False
    await runtime.hub.broadcast({"type": "system.kill_switch", "active": False})
