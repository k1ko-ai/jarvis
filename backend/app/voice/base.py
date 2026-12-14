"""Speech services (Phase 3V, D-22): one interface for recognition and speech, errors with
stable codes. Audio and recognised text never go to the log."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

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
