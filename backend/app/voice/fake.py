"""A stand-in speech service for tests and CI: no network, no key needed."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import httpx2

from app.voice.base import Transcript, VoiceError

FAKE_MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00FAKE-MP3"


@dataclass
class FakeSpeech:
    transcript: Transcript = field(default_factory=lambda: Transcript("Привет, JARVIS", "ru", 0.92, 1.5))
    error: VoiceError | None = None
    voices: int = 3
    calls: list[tuple[str, object]] = field(default_factory=list)
    phrases: tuple[str, ...] = ()  # the phrase list of the last transcribe call

    async def transcribe(self, wav: bytes, locales: Sequence[str], phrases: Sequence[str] = ()) -> Transcript:
        self.calls.append(("transcribe", (len(wav), tuple(locales))))
        self.phrases = tuple(phrases)
        if self.error:
            raise self.error
        return self.transcript

    async def speak(self, text: str, language: str, voice: str) -> bytes:
        self.calls.append(("speak", (text, language, voice)))
        if self.error:
            raise self.error
        return FAKE_MP3

    async def voice_count(self) -> int:
        self.calls.append(("voices", None))
        if self.error:
            raise self.error
        return self.voices


class FakeSpeechFactory:
    """Hands out one shared FakeSpeech and remembers the keys and regions it was built with."""

    def __init__(self) -> None:
        self.speech = FakeSpeech()
        self.built: list[tuple[str, str]] = []

    def __call__(self, api_key: str, region: str, http: httpx2.AsyncClient | None = None) -> FakeSpeech:
        self.built.append((api_key, region))
        return self.speech
