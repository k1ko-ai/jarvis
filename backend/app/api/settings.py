"""Owner settings: display name, language, timezone, auto-lock."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.security.deps import Auth, DbDep, RuntimeDep
from app.services import audit
from app.services.settings import get_user, read_settings, set_value, validate_timezone

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingsUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=64)
    language: Literal["ru", "en", "uz"] | None = None
    timezone: str | None = Field(default=None, max_length=64)
    auto_lock_minutes: int | None = Field(default=None, ge=1, le=240)


@router.get("")
async def get_settings(_ctx: Auth, db: DbDep) -> dict[str, object]:
    return await read_settings(db)


@router.put("")
async def update_settings(
    body: SettingsUpdate, ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, object]:
    user = await get_user(db)
    changes = body.model_dump(exclude_none=True)
    if "timezone" in changes:
        user.timezone = validate_timezone(changes["timezone"])
    if "language" in changes:
        user.ui_language = changes["language"]
    if "display_name" in changes:
        user.display_name = changes["display_name"].strip()
    if "auto_lock_minutes" in changes:
        await set_value(db, "ui.auto_lock_minutes", changes["auto_lock_minutes"])
    if changes:
        await audit.append(db, "settings.update", data={"keys": sorted(changes), "device_id": ctx.device_id})
    await db.commit()
    if "auto_lock_minutes" in changes:
        runtime.auto_lock_minutes = changes["auto_lock_minutes"]
    return await read_settings(db)
