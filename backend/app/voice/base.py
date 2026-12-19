"""Speech services (Phase 3V, D-22): one interface for recognition and speech, errors with
stable codes. Audio and recognised text never go to the log."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx2

# BCP-47 locale → JARVIS language code
LANGUAGE_OF = {"ru-RU": "ru", "uz-UZ": "uz", "en-US": "en"}
LOCALES = tuple(LANGUAGE_OF)


class VoiceError(Exception):
    """A speech call failed; ``code`` is shown to the owner as a translated message."""

    def __init__(self, code: str, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None  # ru | uz | en, None when nothing was heard
    confidence: float  # 0..1
    duration_s: float
    # F-13 diagnostics, numbers only (never text): (confidence, seconds) of each phrase Azure
    # heard, and whether the phrase list was used. They go to the audit to compare runs.
    segments: tuple[tuple[float, float], ...] = ()
    hints_used: bool = False


class SpeechService(Protocol):
    async def transcribe(
        self, wav: bytes, locales: Sequence[str], phrases: Sequence[str] = ()
    ) -> Transcript: ...

    async def speak(self, text: str, language: str, voice: str) -> bytes: ...

    async def voice_count(self) -> int: ...


# (api_key, region, http client or None) → service; tests pass a fake
SpeechFactory = Callable[[str, str, httpx2.AsyncClient | None], SpeechService]

# Phase 3V-2 (D-30): recognition engines. Azure also speaks; the others only recognise.
ENGINES = ("azure", "openai", "elevenlabs")
ENGINE_NAMES = {"azure": "Azure Speech", "openai": "OpenAI", "elevenlabs": "ElevenLabs"}
# errors after which the next engine is tried: the service, not the recording, is the problem
FALLBACK_CODES = frozenset(
    {
        "voice_unavailable",
        "budget_exceeded",  # F-35: OpenAI's share of the AI budget is spent: another service listens
        "voice_timeout",
        "voice_auth",
        "voice_permission",
        "voice_no_credit",
        "voice_rate_limited",
        "voice_rejected",
    }
)


class SttService(Protocol):
    async def transcribe(
        self, wav: bytes, locales: Sequence[str], phrases: Sequence[str] = ()
    ) -> Transcript: ...


# (engine, api_key, http client or None) → recogniser for openai / elevenlabs; tests pass a fake
SttFactory = Callable[[str, str, httpx2.AsyncClient | None], SttService]


async def http_send(
    http: httpx2.AsyncClient | None, service: str, method: str, url: str, timeout_s: float, **kwargs: Any
) -> httpx2.Response:
    """One call to a speech service with errors mapped to stable codes. Keys travel only in the
    headers the caller passes; neither the key nor the URL query goes to the log."""
    client = http or httpx2.AsyncClient(timeout=timeout_s)
    try:
        response = await client.request(method, url, timeout=timeout_s, **kwargs)
    except httpx2.TimeoutException:
        raise VoiceError("voice_timeout", f"{service} did not answer in time", 504) from None
    except httpx2.HTTPError:
        raise VoiceError("voice_unavailable", f"{service} cannot be reached", 502) from None
    finally:
        if http is None:
            await client.aclose()
    status = response.status_code
    reason = _reason(response) if status in (401, 402, 403, 429) else ""
    if status == 402 or reason in NO_CREDIT:  # F-18: no money on the account is not a rate limit
        raise VoiceError("voice_no_credit", f"{service} has no credit left on the account", 402)
    if status in (401, 403):
        if reason == "missing_permissions":  # F-17: the key is valid but lacks access (ElevenLabs)
            raise VoiceError("voice_permission", f"{service} key lacks the permission for this service", 502)
        raise VoiceError("voice_auth", f"{service} refused the key", 502)
    if status == 429:
        raise VoiceError("voice_rate_limited", f"{service} asks to slow down (request limit)", 429)
    if status in (400, 422):
        raise VoiceError("voice_rejected", f"{service} rejected the request (HTTP {status})", 502)
    if status >= 400:
        raise VoiceError("voice_unavailable", f"{service} answered with HTTP {status}", 502)
    return response


# What OpenAI ({"error": {"type", "code"}}) and ElevenLabs ({"detail": {"status"}}) call an empty account.
NO_CREDIT = {"insufficient_quota", "credit_balance_exhausted", "quota_exceeded", "payment_required"}


def _reason(response: httpx2.Response) -> str:
    """The service's own word for a refusal: ElevenLabs detail.status, else OpenAI error.code or type."""
    try:
        body = response.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    detail, error = body.get("detail"), body.get("error")
    if isinstance(detail, dict) and isinstance(detail.get("status"), str):
        return str(detail["status"])
    if isinstance(error, dict):
        for field_name in ("code", "type"):
            value = error.get(field_name)
            if isinstance(value, str) and value in NO_CREDIT:
                return value
    return ""


def response_json(response: httpx2.Response, service: str) -> Any:
    try:
        return response.json()
    except ValueError:
        raise VoiceError("voice_unavailable", f"{service} sent an unreadable answer", 502) from None
