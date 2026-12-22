"""The profile questionnaire (L-2 plan §3.1, D-66): one question per field, no model.

The answers go into one draft row (profile ``interview``) as they are. Each answer passes the
filter first: a refused answer is not stored anywhere (only the refusal, without its text, is in
the Journal) and the same question is asked again. The draft is never given to the model; only
«Подтвердить» turns it into new versions of the two profiles. An unfinished draft is kept for
7 days and a new questionnaire goes on from it. The questionnaire writes no chat messages, so
neither memory nor L-1 learning ever sees its answers.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import new_id, now_iso, to_iso, utcnow
from app.core.errors import ApiError
from app.db.models import ProfileVersion
from app.memory.service import MemoryService
from app.profile import fields as pf
from app.profile import store
from app.services import audit

DRAFT_DAYS = 7
QUESTIONS: tuple[tuple[str, str], ...] = tuple(
    (profile, field.key) for profile in ("owner", "dreams") for field in pf.PROFILES[profile]
)


def _empty() -> dict[str, Any]:
    return {"owner": {}, "dreams": {}, "step": 0}


async def draft(session: AsyncSession) -> ProfileVersion | None:
    """The open draft; one older than 7 days is closed as ``expired`` first."""
    row = await session.scalar(
        select(ProfileVersion).where(ProfileVersion.profile == "interview", ProfileVersion.status == "draft")
    )
    if row is not None and row.expires_at and row.expires_at < now_iso():
        row.status = "expired"
        row.decided_at = now_iso()
        await session.flush()
        return None
    return row


def _data(memory: MemoryService, row: ProfileVersion) -> dict[str, Any]:
    data = store.reveal(memory, row)
    base = _empty()
    base.update({k: v for k, v in data.items() if k in base})
    return base


async def _base(session: AsyncSession, memory: MemoryService, profile: str) -> dict[str, str]:
    """What the profile holds now, or its defaults when it was never saved."""
    row = await store.active(session, profile)
    return await store.current(session, memory, profile) if row else dict(pf.DEFAULTS.get(profile, {}))


async def state(session: AsyncSession, memory: MemoryService) -> dict[str, Any]:
    row = await draft(session)
    if row is None:
        return {"status": "none", "total": len(QUESTIONS)}
    data = _data(memory, row)
    step = int(data["step"])
    out: dict[str, Any] = {
        "status": "review" if step >= len(QUESTIONS) else "asking",
        "step": step,
        "total": len(QUESTIONS),
        "answers": {"owner": data["owner"], "dreams": data["dreams"]},
        "expires_at": row.expires_at,
        # how full each profile will be after «Подтвердить», for the counter on the draft card
        "used": {
            profile: pf.used({**(await _base(session, memory, profile)), **data[profile]})
            for profile in ("owner", "dreams")
        },
        "limits": dict(pf.TOTAL_LIMITS),
    }
    if step < len(QUESTIONS):
        profile, key = QUESTIONS[step]
        known = data[profile].get(key) or (await _base(session, memory, profile)).get(key, "")
        out.update({"profile": profile, "field": key, "value": known})
    return out


async def start(session: AsyncSession, memory: MemoryService) -> ProfileVersion:
    """The open draft, or a new one from the first question."""
    store._require(memory)
    row = await draft(session)
    if row is not None:
        return row
    now = utcnow()
    row = ProfileVersion(
        id=new_id(),
        profile="interview",
        version=0,
        status="draft",
        fields_enc="",
        source="interview",
        created_at=to_iso(now),
        expires_at=to_iso(now + timedelta(days=DRAFT_DAYS)),
    )
    store.seal(memory, row, _empty())
    session.add(row)
    await session.flush()
    return row


async def _open(session: AsyncSession, memory: MemoryService) -> tuple[ProfileVersion, dict[str, Any]]:
    store._require(memory)
    row = await draft(session)
    if row is None:
        raise ApiError(409, "conflict", "There is no questionnaire in progress")
    return row, _data(memory, row)


async def answer(session: AsyncSession, memory: MemoryService, text: str) -> None:
    row, data = await _open(session, memory)
    step = int(data["step"])
    if step >= len(QUESTIONS):
        raise ApiError(409, "conflict", "The questionnaire is finished")
    profile, key = QUESTIONS[step]
    text = text.strip()
    reason = pf.forbidden(text)
    if reason:
        error = await store.reject(session, profile, key, reason, "interview")
        await session.commit()
        raise error
    # The answer is checked as it will be confirmed: with what the profile holds and the other answers,
    # so the draft never takes an answer that «Подтвердить» would refuse (the field or the whole profile).
    # An answer that makes an overfull draft smaller is taken, so it can be shortened step by step.
    merged = {**(await _base(session, memory, profile)), **data[profile]}
    before = pf.used(merged)
    if text:
        merged[key] = text
    else:
        merged.pop(key, None)
    long = pf.too_long(profile, merged)
    if long and (long["field"] != "total" or pf.used(merged) > before):
        raise ApiError(422, "profile_too_long", "The answer is over its limit", long)
    if text:
        data[profile][key] = text
    else:
        data[profile].pop(key, None)
    data["step"] = step + 1
    store.seal(memory, row, data)


async def move(session: AsyncSession, memory: MemoryService, how: str) -> None:
    """``skip`` (the next question), ``back`` (the previous one), ``finish`` (to the draft card) or
    ``edit`` («Исправить» on the card: from the first question again, with the answers kept)."""
    row, data = await _open(session, memory)
    step = int(data["step"])
    if how == "skip":
        step = min(step + 1, len(QUESTIONS))
    elif how == "back":
        step = max(step - 1, 0)
    elif how == "edit":
        step = 0
    else:
        step = len(QUESTIONS)
    data["step"] = step
    store.seal(memory, row, data)


async def confirm(session: AsyncSession, memory: MemoryService) -> list[ProfileVersion]:
    """«Подтвердить»: each profile gets a new version with the answers over what it holds now."""
    row, data = await _open(session, memory)
    made: list[ProfileVersion] = []
    for profile in ("owner", "dreams"):
        merged = {**(await _base(session, memory, profile)), **data[profile]}
        version = await store.save(session, memory, profile, merged, "interview", conversation_id=None)
        if version is not None:
            made.append(version)
    row.status = "confirmed"
    row.decided_at = now_iso()
    return made


async def discard(session: AsyncSession, memory: MemoryService) -> None:
    """«Отменить»: the draft is closed; the profiles do not change."""
    row, _ = await _open(session, memory)
    row.status = "discarded"
    row.decided_at = now_iso()
    store.seal(memory, row, _empty())  # the answers are not kept after «Отменить»
    await audit.append(session, "profile.draft_discarded", target="interview", data={})
