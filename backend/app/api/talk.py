"""Live voice conversation (Phase 3V-3, D-32): WebSocket /api/v1/voice/talk and its settings.

Like /ws, auth is the first message, never the URL (D-07): ``{"type": "auth", "token",
"workspace_id", "language", "resume"?}``. ``resume`` (F-29) is the id of a conversation paused by
leaving the app; it goes on if it is less than 30 minutes old. Then the phone sends binary PCM
16-bit 24 kHz mono and a few JSON messages (``end``, ``confirm``, ``pause``); the laptop sends
binary audio of the answer and JSON events (``ready``, ``conversation``, ``user``, ``assistant``,
``interrupt``, ``confirm``, ``confirm.result``, ``usage``, ``error``, ``end``).
Off in client spaces (CG-1) and during Emergency Stop.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import Workspace
from app.learning import rules as learned_rules
from app.profile import store as profile_store
from app.runtime import Runtime
from app.security.deps import Auth, DbDep, RuntimeDep
from app.services import audit
from app.services import usage as usage_svc
from app.services.settings import get_user
from app.voice import service as voice_svc
from app.voice import talk as talk_svc
from app.voice.base import VoiceError

router = APIRouter(prefix="/voice/talk", tags=["voice"])
log = structlog.get_logger("jarvis.voice.talk")

AUTH_TIMEOUT_S = 5.0
WS_CLOSE_REFUSED = 4403
TAKE_OVER_WAIT_S = 10.0  # F-29: how long a resume waits for the old connection to finish


class TalkRefused(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def _check(db: AsyncSession, runtime: Runtime, workspace_id: str) -> tuple[str, str | None]:
    """Everything that must hold before a conversation starts: returns (OpenAI key, provider id)."""
    if runtime.runs.blocked:
        raise TalkRefused("kill_switch_active")
    workspace = await db.get(Workspace, workspace_id)
    if workspace is None:
        raise TalkRefused("not_found")
    if workspace.contains_client_pii:
        raise TalkRefused("voice_disabled_for_client_data")
    provider = await voice_svc.openai_provider(db)
    key = runtime.secrets.get(provider.secret_ref) if provider else None
    if not key:
        raise TalkRefused("talk_not_configured")
    settings = await talk_svc.read_settings(db)
    usage = await talk_svc.read_usage(db)
    if usage.usd >= float(settings["monthly_limit_usd"]):
        raise TalkRefused("talk_limit_reached")
    if await usage_svc.openai_over_budget(db):  # F-35: the conversation is part of the AI budget
        raise TalkRefused("budget_exceeded")
    return key, provider.id if provider else None


@router.websocket("")
async def talk(websocket: WebSocket) -> None:
    runtime: Runtime = websocket.app.state.runtime
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_S)
    except (TimeoutError, WebSocketDisconnect, ValueError):
        with contextlib.suppress(Exception):
            await websocket.close(code=4401)
        return
    first = first if isinstance(first, dict) and first.get("type") == "auth" else {}
    token = first.get("token") if isinstance(first.get("token"), str) else None
    session = runtime.sessions.get(token) if token else None
    if token is None or session is None or session.locked:
        await websocket.close(code=4401)
        return
    workspace_id = str(first.get("workspace_id") or "")
    # D-35: «auto» (the default) or a manual ru / uz / en
    language = (
        str(first["language"]) if first.get("language") in (*talk_svc.LANGS, talk_svc.AUTO) else talk_svc.AUTO
    )
    device_id = session.device_id
    resume_id = str(first["resume"]) if isinstance(first.get("resume"), str) and first["resume"] else None
    unplayed = first.get("unplayed_s")
    unplayed_s = float(unplayed) if isinstance(unplayed, int | float) and unplayed > 0 else 0.0
    if resume_id:
        # F-29 (5th check): the old connection may still be open (iOS sent «pause» late): pause it
        # first and wait until it has finished, instead of answering «nothing to go on with»
        for live, gone in list(runtime.talk_live.values()):
            if live.talk_id == resume_id:
                live.take_over(unplayed_s)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(gone.wait(), timeout=TAKE_OVER_WAIT_S)
    now = runtime.clock()
    for stale in [k for k, v in runtime.talk_paused.items() if now - v.paused_at > talk_svc.RESUME_WINDOW_S]:
        runtime.talk_paused.pop(stale, None)  # older than 30 minutes: closed; the text is in the chat
    paused = runtime.talk_paused.pop(resume_id, None) if resume_id else None

    async def refuse(code: str) -> None:
        with contextlib.suppress(Exception):
            await websocket.send_json({"type": "error", "code": code})
            await websocket.close(code=WS_CLOSE_REFUSED)

    async with runtime.sessionmaker() as db:
        try:
            key, provider_id = await _check(db, runtime, workspace_id)
            if resume_id and (paused is None or paused.workspace_id != workspace_id):
                raise TalkRefused("talk_resume_expired")
        except TalkRefused as exc:  # Emergency Stop or a client space also end a paused conversation
            await refuse(exc.code)
            return
        if paused is not None:
            language = paused.language
        settings = await talk_svc.read_settings(db)
        timezone = (await get_user(db)).timezone
        rules = ""
        with contextlib.suppress(Exception):  # L-1: a failed read must never stop the conversation
            rules = await learned_rules.block(db, runtime.memory, await db.get(Workspace, workspace_id)) or ""
        profiles = ""
        try:  # L-2: the confirmed profiles, the owner's own only in Personal (D-66)
            profiles = (
                await profile_store.block(db, runtime.memory, await db.get(Workspace, workspace_id)) or ""
            )
        except Exception as exc:  # a failed read must never stop the conversation
            log.warning("profile_read_failed", error_type=type(exc).__name__)
            with contextlib.suppress(Exception):
                await db.rollback()
        rules = "\n\n".join(part for part in (rules, profiles) if part)
        await audit.append(
            db,
            "talk.start",
            target=workspace_id,
            data={
                "device_id": device_id,
                "model": settings["model"],
                "language": language,
                "resumed": paused is not None,
            },
        )
        await db.commit()
    try:
        upstream = await runtime.talk_factory(key, settings["model"])
    except VoiceError as exc:
        log.warning("talk_connect_failed", code=exc.code)
        await refuse(exc.code)
        return

    memory_on = bool(settings["memory"]) and runtime.memory.available

    async def search_memory(db: AsyncSession, query: str) -> list[dict[str, Any]]:
        if not query.strip():
            return []
        hits = await runtime.memory.search(db, workspace_id, query, limit=5)
        return [
            {"content": h.item.content, "date": (h.item.updated_at or h.item.created_at)[:10]} for h in hits
        ]

    def stopped() -> bool:
        current = runtime.sessions.get(token)
        return runtime.runs.blocked or current is None or current.locked

    conversation = talk_svc.TalkSession(
        client=websocket,
        upstream=upstream,
        sessions=runtime.sessionmaker,
        workspace_id=workspace_id,
        device_id=device_id,
        language=language,
        settings=settings,
        limits=talk_svc.Limits(
            max_seconds=runtime.settings.talk_max_seconds,
            silence_seconds=runtime.settings.talk_silence_seconds,
            month_limit_usd=float(settings["monthly_limit_usd"]),
        ),
        clock=time.monotonic,
        stopped=stopped,
        memory_search=search_memory if memory_on else None,
        timezone=timezone,
        rules=rules,
        provider_id=provider_id,
        conversation_id=resume_id if paused is not None and paused.created else None,
    )
    if paused is not None and resume_id:
        conversation.talk_id = resume_id  # F-29: the same id goes on
    reason = "failed"
    gone = asyncio.Event()
    runtime.talk_live[id(conversation)] = (conversation, gone)
    try:
        await upstream.send(talk_svc.session_update(settings, language, timezone, memory_on, rules))
        if paused is not None:
            await conversation.resume(paused)
        await websocket.send_json(
            {
                "type": "ready",
                "model": settings["model"],
                "max_seconds": runtime.settings.talk_max_seconds,
                "conversation_id": conversation.conversation_id,
                "talk_id": conversation.talk_id,  # F-29: what the phone gives back to go on
                "resumed": paused is not None,
            }
        )
        if paused is not None:
            await websocket.send_json({"type": "history", "items": conversation.history})
        reason = await conversation.run()
    except (WebSocketDisconnect, RuntimeError):
        reason = "closed"
    finally:
        try:
            await upstream.close()
            if reason in talk_svc.RESUMABLE:
                # F-29: the owner left the app (or the connection broke): it may go on for 30 minutes
                cut, unanswered, question, unheard = await conversation.leftover()
                runtime.talk_paused[conversation.talk_id] = talk_svc.Paused(
                    workspace_id=workspace_id,
                    language=language,
                    reply_language=conversation.reply_language,
                    seconds_used=conversation.used_seconds + conversation.seconds,
                    paused_at=runtime.clock(),
                    cut=cut,
                    unanswered=unanswered,
                    created=conversation.conversation_id is not None,
                    question=question,
                    unheard=unheard,
                )
        finally:
            runtime.talk_live.pop(id(conversation), None)
            gone.set()
        async with runtime.sessionmaker() as db:
            await audit.append(
                db,
                "talk.end",
                target=workspace_id,
                data={
                    "device_id": device_id,
                    "reason": reason,
                    "seconds": round(conversation.seconds, 1),
                    "cost_usd": round(conversation.session_usd, 4),
                    "turns": conversation.turns,
                    "conversation_id": conversation.conversation_id,
                },
            )
            await db.commit()
    with contextlib.suppress(Exception):
        await websocket.send_json(
            {"type": "end", "reason": reason, "conversation_id": conversation.conversation_id}
        )
        await websocket.close(code=1000)


# ---------------------------------------------------------------- settings


class TalkSettingsIn(BaseModel):
    model: str | None = None
    voice: str | None = None
    monthly_limit_usd: float | None = None
    memory: bool | None = None
    wake_word: bool | None = None


async def _settings_out(db: AsyncSession, runtime: Runtime) -> dict[str, Any]:
    settings = await talk_svc.read_settings(db)
    provider = await voice_svc.openai_provider(db)
    usage = await talk_svc.read_usage(db)
    return {
        **settings,
        "models": list(talk_svc.MODELS),
        "voices": list(talk_svc.VOICES),
        "ready": bool(provider and runtime.secrets.get(provider.secret_ref)),
        "usage": usage.out(float(settings["monthly_limit_usd"])),
    }


@router.get("/settings")
async def get_talk_settings(ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    return await _settings_out(db, runtime)


@router.put("/settings")
async def put_talk_settings(
    body: TalkSettingsIn, ctx: Auth, db: DbDep, runtime: RuntimeDep
) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    try:
        await talk_svc.save_settings(db, changes)
    except (ValueError, TypeError) as exc:
        raise ApiError(422, "validation_error", str(exc)) from None
    await audit.append(db, "talk.settings", data={"device_id": ctx.device_id, "fields": sorted(changes)})
    await db.commit()
    return await _settings_out(db, runtime)
