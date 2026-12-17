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


class FakeSttFactory:
    """Phase 3V-2: one FakeSpeech per recognition engine (openai, elevenlabs); remembers which
    engines were built with which keys."""

    def __init__(self) -> None:
        self.engines: dict[str, FakeSpeech] = {
            "openai": FakeSpeech(transcript=Transcript("Привет, JARVIS (openai)", "ru", 1.0, 1.5)),
            "elevenlabs": FakeSpeech(transcript=Transcript("Привет, JARVIS (elevenlabs)", "ru", 0.95, 1.5)),
        }
        self.built: list[tuple[str, str]] = []

    def __call__(self, engine: str, api_key: str, http: httpx2.AsyncClient | None = None) -> FakeSpeech:
        self.built.append((engine, api_key))
        return self.engines[engine]


# ---------------------------------------------------------------- Phase 3V-3: OpenAI Realtime

FAKE_PCM = b"\x10\x00\x20\x00" * 600  # 0.05 s of 24 kHz 16-bit audio: the «answer»
USAGE = {
    "input_tokens": 120,
    "output_tokens": 60,
    "input_token_details": {"audio_tokens": 100, "text_tokens": 20, "cached_tokens": 0},
    "output_token_details": {"audio_tokens": 50, "text_tokens": 10},
}


def say(heard: str, answer: str, usage: dict[str, object] | None = None) -> list[dict[str, object]]:
    """One spoken turn as OpenAI sends it: the owner's words, then the answer's audio and text."""
    import base64

    return [
        {"type": "input_audio_buffer.speech_started", "item_id": "item_in"},
        {"type": "conversation.item.input_audio_transcription.completed", "item_id": "item_in",
         "transcript": heard},
        {"type": "response.created", "response": {"id": "resp"}},
        {"type": "response.output_audio.delta", "delta": base64.b64encode(FAKE_PCM).decode("ascii")},
        {"type": "response.output_audio_transcript.done", "transcript": answer},
        {"type": "response.done", "response": {"status": "completed", "usage": usage or USAGE}},
    ]  # fmt: skip


def call(name: str, arguments: dict[str, object], call_id: str = "call_1") -> list[dict[str, object]]:
    """A turn in which the model calls a tool instead of speaking."""
    import json

    return [
        {"type": "response.created", "response": {"id": "resp_tool"}},
        {"type": "response.function_call_arguments.done", "call_id": call_id, "name": name,
         "arguments": json.dumps(arguments, ensure_ascii=False)},
        {"type": "response.done", "response": {"status": "completed", "usage": USAGE}},
    ]  # fmt: skip


@dataclass
class FakeRealtime:
    """Plays ``turns`` one by one: the next turn starts after ``turn_bytes`` of the owner's audio,
    or right after a tool result (``response.create``). Records every event the laptop sends."""

    turns: list[list[dict[str, object]]]
    turn_bytes: int = 24_000  # half a second of 24 kHz 16-bit audio
    sent: list[dict[str, object]] = field(default_factory=list)
    closed: bool = False
    _heard: int = 0
    _awaiting_tool: bool = False  # like the real model: no new turn until the tool's result
    _queue: object = None

    def __post_init__(self) -> None:
        import asyncio

        self._queue = asyncio.Queue()

    def _next_turn(self) -> None:
        import asyncio

        assert isinstance(self._queue, asyncio.Queue)
        if self.turns:
            turn = self.turns.pop(0)
            self._awaiting_tool = any(e.get("type") == "response.function_call_arguments.done" for e in turn)
            for event in turn:
                self._queue.put_nowait(event)

    async def send(self, event: dict[str, object]) -> None:
        import base64

        self.sent.append(event)
        if event.get("type") == "input_audio_buffer.append":
            self._heard += len(base64.b64decode(str(event["audio"])))
            if self._heard >= self.turn_bytes and not self._awaiting_tool:
                self._heard = 0
                self._next_turn()
        elif event.get("type") == "response.create" and self._awaiting_tool:
            self._next_turn()  # the answer after a tool's result; other answers are part of a turn

    async def recv(self) -> dict[str, object] | None:
        import asyncio

        assert isinstance(self._queue, asyncio.Queue)
        while not self.closed:
            event = await self._queue.get()
            if isinstance(event, dict) and event.get("type") == "_delay":  # a test's pause between events
                await asyncio.sleep(float(str(event["seconds"])))
                continue
            return event if isinstance(event, dict) else None
        return None

    async def close(self) -> None:
        import asyncio

        self.closed = True
        assert isinstance(self._queue, asyncio.Queue)
        self._queue.put_nowait(None)


@dataclass
class FakeRealtimeFactory:
    """Stands in for ``connect_openai``: tests set ``turns`` (and ``error``) before talking."""

    turns: list[list[dict[str, object]]] = field(default_factory=list)
    error: VoiceError | None = None
    built: list[tuple[str, str]] = field(default_factory=list)  # (key, model)
    last: FakeRealtime | None = None

    async def __call__(self, api_key: str, model: str) -> FakeRealtime:
        self.built.append((api_key, model))
        if self.error:
            raise self.error
        self.last = FakeRealtime([list(turn) for turn in self.turns])
        return self.last
