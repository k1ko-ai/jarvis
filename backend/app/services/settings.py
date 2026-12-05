"""Owner settings and the idempotent seed (DATABASE_SCHEMA §10: Personal workspace + defaults)."""

from __future__ import annotations

import json
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.profiles import seed_profiles
from app.core.clock import new_id, now_iso
from app.core.errors import ApiError
from app.db.models import AppUser, Setting, Workspace

LANGUAGES = ("ru", "en", "uz")
DEFAULTS: dict[str, Any] = {
    "ui.auto_lock_minutes": 15,
    "system.kill_switch": {"active": False, "since": None},
    # CG-1 stays open until the owner records a resolution after legal review (MASTER_BLUEPRINT §20).
    "compliance.cg1": "open",
}


async def seed(session: AsyncSession) -> None:
    if await session.get(AppUser, 1) is None:
        session.add(
            AppUser(
                id=1,
                display_name="",
                pin_hash=None,
                ui_language="ru",
                timezone="Asia/Tashkent",
                created_at=now_iso(),
            )
        )
    personal = await session.scalar(select(Workspace).where(Workspace.kind == "personal"))
    if personal is None:
        session.add(
            Workspace(
                id=new_id(),
                name="Personal",
                kind="personal",
                color="#5B8DEF",
                language="ru",
                currency="UZS",
                contains_client_pii=0,
                archived=0,
                created_at=now_iso(),
            )
        )
    for key, value in DEFAULTS.items():
        if await session.get(Setting, key) is None:
            session.add(Setting(key=key, value_json=json.dumps(value), updated_at=now_iso()))
    await seed_profiles(session)
    await session.commit()


async def get_value(session: AsyncSession, key: str) -> Any:
    row = await session.get(Setting, key)
    return json.loads(row.value_json) if row else DEFAULTS.get(key)


async def set_value(session: AsyncSession, key: str, value: Any) -> None:
    row = await session.get(Setting, key)
    if row is None:
        session.add(Setting(key=key, value_json=json.dumps(value), updated_at=now_iso()))
    else:
        row.value_json = json.dumps(value)
        row.updated_at = now_iso()


async def get_user(session: AsyncSession) -> AppUser:
    user = await session.get(AppUser, 1)
    if user is None:  # seed runs at start-up, so this is a broken database
        raise ApiError(500, "internal_error", "Owner record missing")
    return user


async def read_settings(session: AsyncSession) -> dict[str, Any]:
    user = await get_user(session)
    return {
        "display_name": user.display_name,
        "language": user.ui_language,
        "timezone": user.timezone,
        "auto_lock_minutes": await get_value(session, "ui.auto_lock_minutes"),
        "pin_set": user.pin_hash is not None,
    }


def validate_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ApiError(422, "validation_error", f"Unknown timezone: {name}") from None
    return name
