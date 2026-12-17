"""ElevenLabs recognition (Phase 3V-2, D-30): Scribe v3 batch over REST, checked against
ElevenLabs' documentation on 2026-12-14. Language codes are ISO 639-3 (rus, uzb, eng) as in
their language list; hint words go as repeated ``keyterms`` fields (at most 50 characters,
5 words, none of ``<>{}[]\\``; +20 % price). Sound events such as «(laughter)» are switched off.

The key travels only in the ``xi-api-key`` header. Confidence is the mean word probability
(``exp(logprob)``) over the spoken words."""

from __future__ import annotations

import math
from collections.abc import Sequence

import httpx2

from app.voice.base import Transcript, VoiceError, http_send, response_json

URL = "https://api.elevenlabs.io/v1/speech-to-text"
MODEL = "scribe_v3"
TIMEOUT_S = 30.0
SERVICE = "ElevenLabs"
CODE = {"ru-RU": "rus", "uz-UZ": "uzb", "en-US": "eng"}
LANGUAGE = {"rus": "ru", "ru": "ru", "uzb": "uz", "uz": "uz", "eng": "en", "en": "en"}
BAD_KEYTERM = set("<>{}[]\\")


def keyterm_ok(phrase: str) -> bool:
    return len(phrase) <= 50 and len(phrase.split()) <= 5 and not (set(phrase) & BAD_KEYTERM)


class ElevenLabsSpeech:
    def __init__(self, api_key: str, http: httpx2.AsyncClient | None = None) -> None:
        self._key = api_key
        self._http = http

    async def transcribe(self, wav: bytes, locales: Sequence[str], phrases: Sequence[str] = ()) -> Transcript:
        fields: list[tuple[str, tuple[None, str]]] = [
            ("model_id", (None, MODEL)),
            ("tag_audio_events", (None, "false")),
        ]
        if len(locales) == 1 and locales[0] in CODE:
            fields.append(("language_code", (None, CODE[locales[0]])))
        clean = [p for p in phrases if keyterm_ok(p)]
        fields += [("keyterms", (None, p)) for p in clean]
        try:
            response = await self._send(wav, fields)
        except VoiceError as exc:
            if exc.code != "voice_rejected" or not clean:
                raise
            response = await self._send(wav, [f for f in fields if f[0] != "keyterms"])
            clean = []
        return parse_scribe(response_json(response, SERVICE), hints_used=bool(clean))

    async def _send(self, wav: bytes, fields: list[tuple[str, tuple[None, str]]]) -> httpx2.Response:
        files: list[tuple[str, tuple[str | None, bytes | str] | tuple[str, bytes, str]]] = [
            *fields,
            ("file", ("audio.wav", wav, "audio/wav")),
        ]
        return await http_send(
            self._http,
            SERVICE,
            "POST",
            URL,
            TIMEOUT_S,
            headers={"xi-api-key": self._key, "User-Agent": "JARVIS"},
            files=files,
        )


def parse_scribe(body: object, hints_used: bool = False) -> Transcript:
    if not isinstance(body, dict):
        raise VoiceError("voice_unavailable", "ElevenLabs sent an unreadable answer", 502)
    text = str(body.get("text") or "").strip()
    probabilities = [
        math.exp(min(0.0, float(word.get("logprob") or 0.0)))
        for word in body.get("words") or []
        if isinstance(word, dict) and word.get("type") == "word"
    ]
    confidence = round(sum(probabilities) / len(probabilities), 3) if probabilities and text else 0.0
    if text and not probabilities:
        confidence = 1.0
    return Transcript(
        text=text,
        # D-35: only ru / uz / en; a neighbour found instead (tr, kk, az…) is taken as Uzbek
        language=LANGUAGE.get(str(body.get("language_code") or ""), "uz") if text else None,
        confidence=confidence,
        duration_s=float(body.get("audio_duration_secs") or 0.0),
        hints_used=hints_used,
    )
