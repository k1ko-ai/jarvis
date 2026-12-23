"""L-2 profiles: the form in Settings → Профиль, versions, rollback and the questionnaire.

The profiles are global (not per workspace), so these routes take no ``X-Workspace-Id``; which
workspace sees which profile is decided when a request to the model is built (D-66).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.memory.service import MemoryService
from app.profile import fields as pf
from app.profile import interview, store
from app.security.deps import Auth, DbDep, RuntimeDep
from app.services.settings import get_user

router = APIRouter(prefix="/profile", tags=["profile"])

Profile = Literal["owner", "dreams"]


class FieldsIn(BaseModel):
    fields: dict[str, str] = Field(default_factory=dict)


class RollbackIn(BaseModel):
    version: int = Field(ge=1)


class AnswerIn(BaseModel):
    text: str = Field(default="", max_length=4000)


def _memory(runtime: Any) -> MemoryService:
    return store._require(runtime.memory)


async def _profile_out(db: Any, memory: MemoryService, profile: str) -> dict[str, Any]:
    row = await store.active(db, profile)
    return {
        "version": row.version if row else None,
        "updated_at": row.created_at if row else None,
        "fields": await store.current(db, memory, profile) if row else dict(pf.DEFAULTS.get(profile, {})),
        "limits": {field.key: field.limit for field in pf.PROFILES[profile]},
        "total_limit": pf.TOTAL_LIMITS[profile],
    }


async def _all(db: Any, memory: MemoryService) -> dict[str, Any]:
    return {
        "owner": await _profile_out(db, memory, "owner"),
        "dreams": await _profile_out(db, memory, "dreams"),
        "timezone": (await get_user(db)).timezone,
        "interview": await interview.state(db, memory),
    }


@router.get("")
async def get_profiles(_ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    memory = _memory(runtime)
    out = await _all(db, memory)
    await db.commit()  # an expired draft is closed
    return out


@router.put("/{profile}")
async def put_profile(
    profile: Profile, body: FieldsIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    memory = _memory(runtime)
    row = await store.save(db, memory, profile, dict(body.fields), "settings")
    await db.commit()
    return {**(await _profile_out(db, memory, profile)), "saved": row is not None}


@router.get("/{profile}/versions")
async def list_versions(profile: Profile, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    _memory(runtime)
    return {"items": [store.version_out(row) for row in await store.versions(db, profile)]}


@router.post("/{profile}/rollback")
async def rollback(
    profile: Profile, body: RollbackIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    memory = _memory(runtime)
    await store.rollback(db, memory, profile, body.version)
    await db.commit()
    return await _profile_out(db, memory, profile)


# ---------------------------------------------------------------- questionnaire


@router.post("/interview/start")
async def interview_start(_ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    memory = _memory(runtime)
    await interview.start(db, memory)
    await db.commit()
    return await interview.state(db, memory)


@router.post("/interview/answer")
async def interview_answer(body: AnswerIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    memory = _memory(runtime)
    await interview.answer(db, memory, body.text)
    await db.commit()
    return await interview.state(db, memory)


@router.post("/interview/{how}")
async def interview_move(
    how: Literal["skip", "back", "finish", "edit", "confirm", "discard"],
    _ctx: Auth,
    runtime: RuntimeDep,
    db: DbDep,
) -> dict[str, Any]:
    memory = _memory(runtime)
    if how == "confirm":
        await interview.confirm(db, memory)
    elif how == "discard":
        await interview.discard(db, memory)
    else:
        await interview.move(db, memory, how)
    await db.commit()
    return await _all(db, memory)
