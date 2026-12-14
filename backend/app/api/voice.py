"""Voice in the chat (Phase 3V, API_SPECIFICATION §11): recognise a phrase, speak a reply,
voice settings, the Azure key (write-only) and a connection test.

Privacy: the audio is read into memory (not multipart, which Starlette spools to a temporary
file on disk) and dropped after the call; neither audio nor text goes to the log or the audit
log. Like F-10, the database transaction is closed before every call to Azure."""

from __future__ import annotations

import io
import time
import wave
from typing import Any, Literal

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, not_found
from app.db.models import Conversation, Message, Workspace
from app.runtime import Runtime
from app.security.deps import Auth, DbDep, RuntimeDep, WorkspaceId
from app.services import audit
from app.voice import service as voice_svc
from app.voice.base import LOCALES, SpeechService, VoiceError
from app.voice.formatter import for_speech

log = structlog.get_logger("jarvis.voice")
router = APIRouter(prefix="/voice", tags=["voice"])

LANGUAGE_LOCALE = {"ru": "ru-RU", "uz": "uz-UZ", "en": "en-US"}


def _api_error(exc: VoiceError) -> ApiError:
    return ApiError(exc.status, exc.code, exc.message)


def _not_stopped(runtime: Runtime) -> None:
    if runtime.runs.blocked:
        raise ApiError(409, "kill_switch_active", "Emergency Stop is active; voice is paused")


async def _voice_allowed(db: AsyncSession, workspace_id: str) -> None:
    """Decision B6: no voice in a workspace with client data (the audio would go to the cloud)."""
    workspace = await db.get(Workspace, workspace_id)
    if workspace is None:
        raise not_found("Workspace")
    if workspace.contains_client_pii:
        raise ApiError(
            403,
            "voice_disabled_for_client_data",
            "Voice is off in a workspace with client data (D-15, CG-1)",
        )


def _speech(runtime: Runtime, settings: dict[str, Any]) -> SpeechService:
    try:
        return runtime.speech_factory(voice_svc.api_key(runtime.secrets), settings["region"], None)
    except VoiceError as exc:
        raise _api_error(exc) from None


async def _read_audio(request: Request, max_bytes: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise ApiError(413, "audio_too_long", "The recording is too large")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            raise ApiError(413, "audio_too_long", "The recording is too large")
        chunks.append(chunk)
    return b"".join(chunks)


# ---------------------------------------------------------------- recognise


@router.post("/transcribe")
async def transcribe(
    request: Request,
    workspace_id: WorkspaceId,
    ctx: Auth,
    db: DbDep,
    runtime: RuntimeDep,
    language: Literal["auto", "ru", "uz", "en"] = "auto",
) -> dict[str, Any]:
    _not_stopped(runtime)
    await _voice_allowed(db, workspace_id)
    await db.commit()  # F-10: the upload from a phone may be slow; hold no write lock meanwhile
    audio = await _read_audio(request, runtime.settings.voice_max_bytes)
    try:
        seconds = voice_svc.wav_seconds(audio, runtime.settings.voice_max_seconds)
        settings = await voice_svc.read_settings(db)
        speech = _speech(runtime, settings)
        await voice_svc.check_limit(db, settings, stt_seconds=seconds)
        await db.commit()  # F-10: no write lock while Azure works
        locales = settings["languages"] if language == "auto" else [LANGUAGE_LOCALE[language]]
        # F-12: only the chosen language's hints; none when Azure guesses the language
        phrases = [] if language == "auto" else settings["phrases"].get(language, [])
        result = await speech.transcribe(audio, locales, phrases)
    except VoiceError as exc:
        raise _api_error(exc) from None
    await voice_svc.add_usage(db, stt_seconds=seconds)
    await audit.append(
        db,
        "voice.transcribe",
        target=workspace_id,
        data={
            "seconds": round(seconds, 1),
            "language": result.language,
            "confidence": result.confidence,
            # F-13: numbers only — whether hints went to Azure and each heard phrase's confidence/length
            "hints": result.hints_used,
            "segments": [list(s) for s in result.segments],
            "device_id": ctx.device_id,
        },
    )
    await db.commit()
    return {
        "text": result.text,
        "language": result.language,
        "confidence": result.confidence,
        "duration_s": round(seconds, 1),
    }


# ---------------------------------------------------------------- speak


class SpeakIn(BaseModel):
    message_id: str = Field(min_length=1, max_length=40)


@router.post("/speak")
async def speak(
    body: SpeakIn, workspace_id: WorkspaceId, ctx: Auth, db: DbDep, runtime: RuntimeDep
) -> Response:
    _not_stopped(runtime)
    await _voice_allowed(db, workspace_id)
    message = await db.scalar(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.id == body.message_id, Conversation.workspace_id == workspace_id)
    )
    if message is None or message.role != "assistant" or message.status != "done":
        raise not_found("Message")
    language = message.language if message.language in ("ru", "uz", "en") else "ru"
    text = for_speech(message.content, language)
    if not text:
        raise ApiError(422, "nothing_to_speak", "This reply has nothing to read aloud")
    try:
        settings = await voice_svc.read_settings(db)
        speech = _speech(runtime, settings)
        await voice_svc.check_limit(db, settings, tts_chars=len(text))
        await db.commit()  # F-10: no write lock while Azure works
        audio = await speech.speak(text, language, settings["voices"][language])
    except VoiceError as exc:
        raise _api_error(exc) from None
    await voice_svc.add_usage(db, tts_chars=len(text))
    await audit.append(
        db,
        "voice.speak",
        target=message.id,
        data={"chars": len(text), "language": language, "device_id": ctx.device_id},
    )
    await db.commit()
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


SAMPLES = {
    "ru": "Здравствуйте, я JARVIS. Так звучит мой голос.",
    "uz": "Assalomu alaykum, men JARVIS. Mening ovozim shunday.",
    "en": "Hello, I am JARVIS. This is how my voice sounds.",
}


class PreviewIn(BaseModel):
    language: Literal["ru", "uz", "en"]
    voice: str = Field(min_length=1, max_length=60)


@router.post("/preview")
async def preview(body: PreviewIn, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> Response:
    """«Прослушать» in Settings → Голос: a fixed sample in the chosen voice, before it is saved."""
    _not_stopped(runtime)
    text = SAMPLES[body.language]
    try:
        settings = await voice_svc.read_settings(db)
        voice_svc.validate_settings({**settings, "voices": {**settings["voices"], body.language: body.voice}})
        speech = _speech(runtime, settings)
        await voice_svc.check_limit(db, settings, tts_chars=len(text))
        await db.commit()  # F-10: no write lock while Azure works
        audio = await speech.speak(text, body.language, body.voice)
    except VoiceError as exc:
        raise _api_error(exc) from None
    await voice_svc.add_usage(db, tts_chars=len(text))
    await audit.append(
        db, "voice.speak", data={"chars": len(text), "language": body.language, "device_id": ctx.device_id}
    )
    await db.commit()
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- settings and key


class VoiceSettingsIn(BaseModel):
    region: str | None = Field(default=None, max_length=30)
    languages: list[str] | None = Field(default=None, max_length=len(LOCALES))
    voices: dict[str, str] | None = None
    monthly_limit_usd: float | None = None
    price_stt_per_hour_usd: float | None = None
    price_tts_per_million_chars_usd: float | None = None
    phrases: dict[str, list[str]] | None = None  # per language (F-12)


async def _settings_out(db: AsyncSession, runtime: Runtime) -> dict[str, Any]:
    settings = await voice_svc.read_settings(db)
    usage = await voice_svc.read_usage(db)
    return {
        **settings,
        "key_set": voice_svc.key_set(runtime.secrets),
        "usage": usage.out(settings),
        "max_seconds": runtime.settings.voice_max_seconds,
    }


@router.get("/settings")
async def get_settings(_ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    return await _settings_out(db, runtime)


@router.put("/settings")
async def put_settings(body: VoiceSettingsIn, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    await voice_svc.save_settings(db, changes)
    await audit.append(db, "voice.settings", data={"changed": sorted(changes), "device_id": ctx.device_id})
    await db.commit()
    return await _settings_out(db, runtime)


class KeyIn(BaseModel):
    value: str = Field(min_length=8, max_length=256)


@router.put("/key", status_code=204)
async def put_key(body: KeyIn, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> None:
    runtime.secrets.set(voice_svc.KEY_SECRET, body.value.strip())
    await audit.append(db, "secret.set", target=voice_svc.KEY_SECRET, data={"device_id": ctx.device_id})
    await db.commit()


@router.delete("/key", status_code=204)
async def delete_key(ctx: Auth, db: DbDep, runtime: RuntimeDep) -> None:
    if not runtime.secrets.delete(voice_svc.KEY_SECRET):
        raise not_found("Key")
    await audit.append(db, "secret.delete", target=voice_svc.KEY_SECRET, data={"device_id": ctx.device_id})
    await db.commit()


def _silence_wav(seconds: float = 1.0) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(voice_svc.SAMPLE_RATE)
        wav.writeframes(b"\x00\x00" * int(voice_svc.SAMPLE_RATE * seconds))
    return buffer.getvalue()


@router.post("/test")
async def test_connection(ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    """The voice list (free) and one second of silence through recognition: shows whether this
    key and region can do both, e.g. whether the free tier offers fast transcription.
    One locale only (V-1): with several, Azure first tries to identify the language, and on
    silence it answers 422 «No language was identified», which looked like an outage."""
    _not_stopped(runtime)
    settings = await voice_svc.read_settings(db)
    speech = _speech(runtime, settings)
    await db.commit()
    started = time.perf_counter()
    step = "voices"
    try:
        voices = await speech.voice_count()
        step = "recognition"
        await speech.transcribe(_silence_wav(), settings["languages"][:1])
    except VoiceError as exc:
        result: dict[str, Any] = {
            "ok": False,
            "step": step,
            "error": {"code": exc.code, "message": exc.message},
        }
    else:
        await voice_svc.add_usage(db, stt_seconds=1.0)
        result = {"ok": True, "voices": voices}
    result["latency_ms"] = int((time.perf_counter() - started) * 1000)
    await audit.append(db, "voice.test", data={"ok": result["ok"], "step": step, "device_id": ctx.device_id})
    await db.commit()
    return result
