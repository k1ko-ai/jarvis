"""Voice settings, the Azure key, the monthly cost limit (owner decision B7: $5) and audio checks.

The key lives only in the SecretStore (``voice.azure.api_key``, decision B1); settings and the
month's usage are rows in ``settings``. Nothing here keeps audio or recognised text."""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_iso
from app.core.errors import ApiError
from app.platform.secrets import SecretStore
from app.services.settings import get_value, set_value
from app.voice.azure import REGION_RE, VOICE_RE
from app.voice.base import LOCALES, VoiceError

KEY_SECRET = "voice.azure.api_key"  # noqa: S105 (SecretStore entry name, not a value)
SETTINGS_KEY = "voice.settings"
USAGE_KEY = "voice.usage"
SAMPLE_RATE = 16_000
MIN_SECONDS = 0.3

DEFAULT_SETTINGS: dict[str, Any] = {
    "region": "eastus",  # the owner's resource: East US, F0 (2026-12-13)
    "languages": list(LOCALES),
    "voices": {"ru": "ru-RU-DmitryNeural", "uz": "uz-UZ-SardorNeural", "en": "en-US-GuyNeural"},
    "monthly_limit_usd": 5.0,
    # Azure's price page shows no numbers without JavaScript (step 0): cautious estimates, so the
    # limit stops early rather than late. The owner can set the real prices in Settings → Voice.
    "price_stt_per_hour_usd": 1.0,
    "price_tts_per_million_chars_usd": 16.0,
    # F-11, F-12: words Azure should expect (phrase list), one list per language: Russian hints made
    # Uzbek recognition worse. F-13: Russian is empty by default (owner's choice) — with hints the
    # owner's iPhone got junk tags in Russian text. Names and terms only, never client data (CG-1).
    "phrases": {
        "ru": [],
        "uz": ["Jarvis", "DREAMS", "viza"],
        "en": ["JARVIS", "DREAMS", "visa"],
    },
}
MAX_PHRASES = 100
MAX_PHRASE_CHARS = 50


# ---------------------------------------------------------------- settings


async def read_settings(session: AsyncSession) -> dict[str, Any]:
    stored = await get_value(session, SETTINGS_KEY) or {}
    merged = {**DEFAULT_SETTINGS, **{k: v for k, v in stored.items() if k in DEFAULT_SETTINGS}}
    merged["voices"] = {**DEFAULT_SETTINGS["voices"], **(stored.get("voices") or {})}
    # a one-list value from before F-12 is dropped: each language gets its own defaults
    phrases = stored.get("phrases")
    merged["phrases"] = {**DEFAULT_SETTINGS["phrases"], **(phrases if isinstance(phrases, dict) else {})}
    return merged


def validate_settings(values: dict[str, Any]) -> dict[str, Any]:
    if not REGION_RE.fullmatch(str(values["region"])):
        raise ApiError(422, "validation_error", "Region must be an Azure region name such as eastus")
    languages = list(dict.fromkeys(values["languages"]))
    if not languages or any(lang not in LOCALES for lang in languages):
        raise ApiError(422, "validation_error", f"Languages must be chosen from {', '.join(LOCALES)}")
    values["languages"] = languages
    for lang, voice in values["voices"].items():
        if (
            lang not in ("ru", "uz", "en")
            or not VOICE_RE.fullmatch(str(voice))
            or not voice.startswith({"ru": "ru-", "uz": "uz-", "en": "en-"}[lang])
        ):
            raise ApiError(422, "validation_error", f"Voice for {lang!r} must be an Azure neural voice")
    for key in ("monthly_limit_usd", "price_stt_per_hour_usd", "price_tts_per_million_chars_usd"):
        number = float(values[key])
        if not 0 <= number <= 1000:
            raise ApiError(422, "validation_error", f"{key} must be between 0 and 1000")
        values[key] = number
    if not isinstance(values["phrases"], dict) or any(
        lang not in ("ru", "uz", "en") for lang in values["phrases"]
    ):
        raise ApiError(422, "validation_error", "Phrase hints are given per language: ru, uz, en")
    values["phrases"] = {lang: _clean_phrases(words) for lang, words in values["phrases"].items()}
    return values


def _clean_phrases(words: Any) -> list[str]:
    phrases = [str(p).strip() for p in words] if isinstance(words, list) else None
    if phrases is not None:
        phrases = list(dict.fromkeys(p for p in phrases if p))
    if (
        phrases is None
        or len(phrases) > MAX_PHRASES
        or any(len(p) > MAX_PHRASE_CHARS or not p.isprintable() for p in phrases)
    ):
        raise ApiError(
            422,
            "validation_error",
            f"Phrase hints: at most {MAX_PHRASES} per language, "
            f"each up to {MAX_PHRASE_CHARS} printable characters",
        )
    return phrases


async def save_settings(session: AsyncSession, values: dict[str, Any]) -> dict[str, Any]:
    current = await read_settings(session)
    if isinstance(values.get("phrases"), dict):  # a change to one language keeps the others
        values = {**values, "phrases": {**current["phrases"], **values["phrases"]}}
    clean = validate_settings({**current, **values})
    await set_value(session, SETTINGS_KEY, clean)
    return clean


# ---------------------------------------------------------------- key


def key_set(secrets: SecretStore) -> bool:
    return bool(secrets.get(KEY_SECRET))


def api_key(secrets: SecretStore) -> str:
    key = secrets.get(KEY_SECRET)
    if not key:
        raise VoiceError(
            "voice_not_configured", "Voice is not set up: add the Azure key in Settings → Voice", 409
        )
    return key


# ---------------------------------------------------------------- usage and the limit


@dataclass
class Usage:
    month: str
    stt_seconds: float = 0.0
    tts_chars: int = 0

    def cost(self, prices: dict[str, Any]) -> float:
        return round(
            self.stt_seconds / 3600 * float(prices["price_stt_per_hour_usd"])
            + self.tts_chars / 1_000_000 * float(prices["price_tts_per_million_chars_usd"]),
            4,
        )

    def out(self, prices: dict[str, Any]) -> dict[str, Any]:
        return {
            "month": self.month,
            "stt_seconds": round(self.stt_seconds, 1),
            "tts_chars": self.tts_chars,
            "cost_usd": self.cost(prices),
            "limit_usd": float(prices["monthly_limit_usd"]),
        }


def _this_month() -> str:
    return now_iso()[:7]


async def read_usage(session: AsyncSession) -> Usage:
    stored = await get_value(session, USAGE_KEY) or {}
    month = _this_month()
    if stored.get("month") != month:  # a new month starts from zero
        return Usage(month)
    return Usage(month, float(stored.get("stt_seconds", 0)), int(stored.get("tts_chars", 0)))


async def check_limit(
    session: AsyncSession, prices: dict[str, Any], stt_seconds: float = 0, tts_chars: int = 0
) -> None:
    """Refuse a call that would take this month past the limit (B7)."""
    usage = await read_usage(session)
    planned = Usage(usage.month, usage.stt_seconds + stt_seconds, usage.tts_chars + tts_chars)
    if planned.cost(prices) > float(prices["monthly_limit_usd"]):
        raise VoiceError(
            "voice_limit_reached",
            "This month's voice limit is reached; raise it in Settings → Voice",
            429,
        )


async def add_usage(session: AsyncSession, stt_seconds: float = 0, tts_chars: int = 0) -> None:
    usage = await read_usage(session)
    await set_value(
        session,
        USAGE_KEY,
        {
            "month": usage.month,
            "stt_seconds": usage.stt_seconds + stt_seconds,
            "tts_chars": usage.tts_chars + tts_chars,
        },
    )


# ---------------------------------------------------------------- audio


def wav_seconds(audio: bytes, max_seconds: float) -> float:
    """Accept only what the browser makes: 16 kHz, mono, 16-bit PCM WAV, 0.3 s to the limit."""
    try:
        with wave.open(io.BytesIO(audio)) as wav:
            ok = wav.getnchannels() == 1 and wav.getsampwidth() == 2 and wav.getframerate() == SAMPLE_RATE
            seconds: float = int(wav.getnframes()) / SAMPLE_RATE
    except (wave.Error, EOFError):
        raise VoiceError("audio_invalid", "The recording is not a 16 kHz mono WAV", 422) from None
    if not ok:
        raise VoiceError("audio_invalid", "The recording is not a 16 kHz mono WAV", 422)
    if seconds > max_seconds:
        raise VoiceError("audio_too_long", f"A phrase may last at most {int(max_seconds)} seconds", 413)
    if seconds < MIN_SECONDS:
        raise VoiceError("audio_invalid", "The recording is too short", 422)
    return seconds
