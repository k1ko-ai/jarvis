"""Voice in the chat (Phase 3V, API_SPECIFICATION §11): recognise a phrase, speak a reply,
voice settings, the keys (write-only) and a connection test.

Phase 3V-2 (D-30): three recognition engines (Azure, OpenAI, ElevenLabs) tried in the order set
per language, Claude's correction of the text, a one-off comparison of the engines on the
owner's phrases, and a dictionary the owner fills by approving corrections.

Privacy: the audio is read into memory (not multipart, which Starlette spools to a temporary
file on disk) and dropped after the call; neither audio nor text goes to the log or the audit
log. Like F-10, the database transaction is closed before every call to Azure."""

from __future__ import annotations

import asyncio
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
from app.services.settings import get_value, set_value
from app.voice import service as voice_svc
from app.voice import tts_compare
from app.voice.base import ENGINES, FALLBACK_CODES, LOCALES, SpeechService, SttService, VoiceError
from app.voice.correct import correct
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


async def _recogniser(
    runtime: Runtime, db: AsyncSession, settings: dict[str, Any], engine: str
) -> SttService | None:
    """The engine's recogniser, or None when its key is not set up."""
    key = await voice_svc.engine_key(db, runtime.secrets, engine)
    if not key:
        return None
    if engine == "azure":
        return runtime.speech_factory(key, settings["region"], None)
    return runtime.stt_factory(engine, key, None)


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
    except VoiceError as exc:
        raise _api_error(exc) from None
    settings = await voice_svc.read_settings(db)
    locales = settings["languages"] if language == "auto" else [LANGUAGE_LOCALE[language]]
    # F-12: only the chosen language's hints; none when the service finds the language itself.
    # D-35: «Авто» (the default) asks ElevenLabs Scribe to find it, Azure (choosing among the
    # configured languages) is the fallback.
    phrases = [] if language == "auto" else settings["phrases"].get(language, [])
    order = ["elevenlabs", "azure"] if language == "auto" else settings["engines"][language]
    result, engine, fallbacks = None, None, []
    last_error: VoiceError | None = None
    for candidate in order:
        recogniser = await _recogniser(runtime, db, settings, candidate)
        if recogniser is None:
            continue
        try:
            await voice_svc.check_limit(db, settings, stt_seconds=seconds, engine=candidate)
            await db.commit()  # F-10: no write lock while the service works
            result = await recogniser.transcribe(audio, locales, phrases)
        except VoiceError as exc:
            if exc.code not in FALLBACK_CODES:
                raise _api_error(exc) from None
            last_error = exc
            fallbacks.append({"engine": candidate, "code": exc.code})
            log.warning("voice_engine_failed", engine=candidate, error=exc.code)
            continue
        engine = candidate
        break
    if result is None or engine is None:
        raise _api_error(
            last_error
            or VoiceError(
                "voice_not_configured", "Voice is not set up: add a recognition key in Settings → Voice", 409
            )
        )
    original = result.text
    fixed = None
    if settings["correct"] and original:
        workspace = await db.get(Workspace, workspace_id)
        if workspace is not None:
            said = result.language or (language if language != "auto" else "ru")
            fixed = await correct(
                db,
                runtime.llm,
                workspace,
                original,
                said,
                settings["dictionary"],
                settings["phrases"].get(said, []),
            )
    await voice_svc.add_usage(
        db, stt_seconds=seconds, engine=engine, correction_usd=fixed.cost_usd if fixed else 0.0
    )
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
            # 3V-2: which engine answered, which failed first, whether Claude changed the text
            "engine": engine,
            "fallbacks": fallbacks,
            "corrected": bool(fixed and fixed.corrected),
            "device_id": ctx.device_id,
        },
    )
    await db.commit()
    return {
        "text": fixed.text if fixed else original,
        "original": original,
        "corrected": bool(fixed and fixed.corrected),
        "engine": engine,
        "language": result.language,
        "confidence": result.confidence,
        "duration_s": round(seconds, 1),
    }


@router.post("/compare")
async def compare(
    request: Request,
    ctx: Auth,
    db: DbDep,
    runtime: RuntimeDep,
    language: Literal["ru", "uz", "en"] = "ru",
) -> dict[str, Any]:
    """3V-2 comparison in Settings → Голос: the same recording goes to every engine that is set up,
    at the same time. The audio stays in memory; no correction, nothing stored but the numbers."""
    _not_stopped(runtime)
    await db.commit()
    audio = await _read_audio(request, runtime.settings.voice_max_bytes)
    try:
        seconds = voice_svc.wav_seconds(audio, runtime.settings.voice_max_seconds)
    except VoiceError as exc:
        raise _api_error(exc) from None
    settings = await voice_svc.read_settings(db)
    ready: dict[str, SttService] = {}
    for engine in ENGINES:
        recogniser = await _recogniser(runtime, db, settings, engine)
        if recogniser is not None:
            ready[engine] = recogniser
    if not ready:
        raise ApiError(
            409, "voice_not_configured", "Voice is not set up: add a recognition key in Settings → Voice"
        )
    for engine in ready:
        try:
            await voice_svc.check_limit(db, settings, stt_seconds=seconds * len(ready), engine=engine)
        except VoiceError as exc:
            raise _api_error(exc) from None
    await db.commit()  # F-10: no write lock while the services work
    locales = [LANGUAGE_LOCALE[language]]
    phrases = settings["phrases"].get(language, [])

    async def one(engine: str, recogniser: SttService) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            result = await recogniser.transcribe(audio, locales, phrases)
        except VoiceError as exc:
            return {
                "engine": engine,
                "ok": False,
                "error": {"code": exc.code, "message": exc.message},
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        return {
            "engine": engine,
            "ok": True,
            "text": result.text,
            "confidence": result.confidence,
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }

    results = await asyncio.gather(*(one(e, r) for e, r in ready.items()))
    for item in results:
        if item["ok"]:
            await voice_svc.add_usage(db, stt_seconds=seconds, engine=item["engine"])
    await audit.append(
        db,
        "voice.compare",
        data={
            "seconds": round(seconds, 1),
            "language": language,
            "engines": [
                {"engine": r["engine"], "ok": r["ok"], "latency_ms": r["latency_ms"]} for r in results
            ],
            "device_id": ctx.device_id,
        },
    )
    await db.commit()
    return {"language": language, "duration_s": round(seconds, 1), "results": list(results)}


class VoteIn(BaseModel):
    language: Literal["ru", "uz", "en"]
    engine: Literal["azure", "openai", "elevenlabs"]


async def _votes(db: AsyncSession) -> dict[str, dict[str, int]]:
    stored = await get_value(db, voice_svc.COMPARE_KEY) or {}
    return {
        lang: {e: int((stored.get(lang) or {}).get(e, 0)) for e in ENGINES} for lang in ("ru", "uz", "en")
    }


@router.post("/compare/vote")
async def vote(body: VoteIn, ctx: Auth, db: DbDep) -> dict[str, Any]:
    """The owner marks which engine heard a comparison phrase best."""
    votes = await _votes(db)
    votes[body.language][body.engine] += 1
    await set_value(db, voice_svc.COMPARE_KEY, votes)
    await audit.append(
        db,
        "voice.compare.vote",
        data={"language": body.language, "engine": body.engine, "device_id": ctx.device_id},
    )
    await db.commit()
    return {"votes": votes}


@router.delete("/compare/votes")
async def reset_votes(ctx: Auth, db: DbDep) -> dict[str, Any]:
    await set_value(db, voice_svc.COMPARE_KEY, {})
    await audit.append(db, "voice.compare.reset", data={"device_id": ctx.device_id})
    await db.commit()
    return {"votes": await _votes(db)}


class DictionaryIn(BaseModel):
    language: Literal["ru", "uz", "en"]
    wrong: str = Field(min_length=1, max_length=voice_svc.MAX_PHRASE_CHARS)
    right: str = Field(min_length=1, max_length=voice_svc.MAX_PHRASE_CHARS)


@router.post("/dictionary")
async def add_to_dictionary(body: DictionaryIn, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    """3V-2: the owner approved «wrong → right» after editing a recognised word. The pair goes to
    the glossary Claude uses, and the right word to that language's hint words."""
    settings = await voice_svc.read_settings(db)
    pairs = [*settings["dictionary"][body.language], {"wrong": body.wrong, "right": body.right}]
    phrases = settings["phrases"][body.language]
    right = body.right.strip()
    if right not in phrases and len(phrases) < voice_svc.MAX_PHRASES:
        phrases = [*phrases, right]
    await voice_svc.save_settings(
        db, {"dictionary": {body.language: pairs}, "phrases": {body.language: phrases}}
    )
    # the words are names and terms the owner chose; the audit keeps only the language
    await audit.append(db, "voice.dictionary", data={"language": body.language, "device_id": ctx.device_id})
    await db.commit()
    return await _settings_out(db, runtime)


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


# ---------------------------------------------------------------- UZ-1: «Сравнить голоса»


async def _tts_state(db: AsyncSession) -> dict[str, Any]:
    stored = await get_value(db, tts_compare.SETTING)
    if isinstance(stored, dict) and "numbers" in stored:
        return dict(stored)
    state = tts_compare.new_state()
    await set_value(db, tts_compare.SETTING, state)
    await db.commit()
    return state


@router.get("/tts-compare")
async def tts_compare_view(_ctx: Auth, db: DbDep) -> dict[str, Any]:
    return tts_compare.view(await _tts_state(db))


class TtsPlayIn(BaseModel):
    phrase: int = Field(ge=1, le=len(tts_compare.PHRASES))
    n: int = Field(ge=1, le=20)


@router.post("/tts-compare/play")
async def tts_compare_play(body: TtsPlayIn, ctx: Auth, db: DbDep, runtime: RuntimeDep) -> Response:
    """One phrase in one numbered voice; the audio goes to the browser only, never to disk."""
    _not_stopped(runtime)
    option = tts_compare.option_of(await _tts_state(db), body.n)
    if option is None:
        raise not_found("Voice")
    text = tts_compare.text_for(option, body.phrase)
    try:
        settings = await voice_svc.read_settings(db)
        speech = _speech(runtime, settings)
        await voice_svc.check_limit(db, settings, tts_chars=len(text))
        await db.commit()  # F-10: no write lock while Azure works
        audio = await speech.speak(text, "uz", option.voice)
    except VoiceError as exc:
        raise _api_error(exc) from None
    await voice_svc.add_usage(db, tts_chars=len(text))
    await audit.append(
        db, "voice.speak", data={"chars": len(text), "language": "uz", "device_id": ctx.device_id}
    )
    await db.commit()
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


class TtsMarkIn(BaseModel):
    phrase: int = Field(ge=1, le=len(tts_compare.PHRASES))
    script: Literal["latn", "cyrl"]
    n: int = Field(ge=1, le=20)
    score: int | None = Field(default=None, ge=1, le=5)
    note: str = Field(default="", max_length=300)


@router.put("/tts-compare/mark")
async def tts_compare_mark(body: TtsMarkIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    state = await _tts_state(db)
    option = tts_compare.option_of(state, body.n)
    if option is None or option.script != body.script:
        raise not_found("Voice")
    state["marks"][f"{body.phrase}-{body.script}:{body.n}"] = {"score": body.score, "note": body.note.strip()}
    await set_value(db, tts_compare.SETTING, state)
    await db.commit()
    return tts_compare.view(state)


@router.post("/tts-compare/reveal")
async def tts_compare_reveal(ctx: Auth, db: DbDep) -> dict[str, Any]:
    state = await _tts_state(db)
    state["revealed"] = True
    await set_value(db, tts_compare.SETTING, state)
    await audit.append(db, "voice.tts_compare.reveal", data={"device_id": ctx.device_id})
    await db.commit()
    return tts_compare.view(state)


# ---------------------------------------------------------------- settings and key


class VoiceSettingsIn(BaseModel):
    region: str | None = Field(default=None, max_length=30)
    languages: list[str] | None = Field(default=None, max_length=len(LOCALES))
    voices: dict[str, str] | None = None
    monthly_limit_usd: float | None = None
    price_stt_per_hour_usd: float | None = None
    price_tts_per_million_chars_usd: float | None = None
    phrases: dict[str, list[str]] | None = None  # per language (F-12)
    engines: dict[str, list[str]] | None = None  # 3V-2: recognition order per language
    price_openai_per_hour_usd: float | None = None
    price_elevenlabs_per_hour_usd: float | None = None
    correct: bool | None = None
    dictionary: dict[str, list[dict[str, str]]] | None = None


async def _settings_out(db: AsyncSession, runtime: Runtime) -> dict[str, Any]:
    settings = await voice_svc.read_settings(db)
    usage = await voice_svc.read_usage(db)
    return {
        **settings,
        "key_set": voice_svc.key_set(runtime.secrets),
        "engines_ready": await voice_svc.engines_ready(db, runtime.secrets),
        "votes": await _votes(db),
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


KeyEngine = Literal["azure", "elevenlabs"]  # OpenAI uses the OpenAI provider's key (C1)


@router.put("/key", status_code=204)
async def put_key(
    body: KeyIn, ctx: Auth, db: DbDep, runtime: RuntimeDep, engine: KeyEngine = "azure"
) -> None:
    name = voice_svc.KEY_SECRETS[engine]
    runtime.secrets.set(name, body.value.strip())
    await audit.append(db, "secret.set", target=name, data={"device_id": ctx.device_id})
    await db.commit()


@router.delete("/key", status_code=204)
async def delete_key(ctx: Auth, db: DbDep, runtime: RuntimeDep, engine: KeyEngine = "azure") -> None:
    name = voice_svc.KEY_SECRETS[engine]
    if not runtime.secrets.delete(name):
        raise not_found("Key")
    await audit.append(db, "secret.delete", target=name, data={"device_id": ctx.device_id})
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
async def test_connection(
    ctx: Auth, db: DbDep, runtime: RuntimeDep, engine: Literal["azure", "openai", "elevenlabs"] = "azure"
) -> dict[str, Any]:
    """Azure: the voice list (free), then one second of silence through recognition — shows whether
    this key and region can do both, e.g. whether the free tier offers fast transcription.
    OpenAI and ElevenLabs: the second of silence only. One locale only (V-1): with several, Azure
    first tries to identify the language, and on silence it answers 422 «No language was identified»,
    which looked like an outage."""
    _not_stopped(runtime)
    settings = await voice_svc.read_settings(db)
    if engine == "azure":
        speech = _speech(runtime, settings)
        recogniser: SttService | None = speech
    else:
        recogniser = await _recogniser(runtime, db, settings, engine)
        if recogniser is None:
            raise ApiError(409, "voice_not_configured", "This recognition service has no key yet")
    await db.commit()
    started = time.perf_counter()
    step = "voices" if engine == "azure" else "recognition"
    voices = None
    try:
        if engine == "azure":
            voices = await speech.voice_count()
            step = "recognition"
        assert recogniser is not None
        await recogniser.transcribe(_silence_wav(), settings["languages"][:1])
    except VoiceError as exc:
        result: dict[str, Any] = {
            "ok": False,
            "step": step,
            "error": {"code": exc.code, "message": exc.message},
        }
    else:
        await voice_svc.add_usage(db, stt_seconds=1.0, engine=engine)
        result = {"ok": True, "voices": voices}
    result["engine"] = engine
    result["latency_ms"] = int((time.perf_counter() - started) * 1000)
    await audit.append(
        db,
        "voice.test",
        data={"ok": result["ok"], "step": step, "engine": engine, "device_id": ctx.device_id},
    )
    await db.commit()
    return result
