"""PIN check for sensitive actions (restore, backup password, pairing a new device)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.security.auth import verify_pin
from app.security.deps import AuthContext
from app.services import audit
from app.services.settings import get_user


async def check_pin(runtime: Any, db: AsyncSession, ctx: AuthContext, pin: str, action: str) -> None:
    """Raise 429 while throttled and 401 on a wrong PIN (audited as ``action``, deny)."""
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
