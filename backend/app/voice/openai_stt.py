"""OpenAI recognition (Phase 3V-2, D-30): ``gpt-transcribe`` over REST, checked against OpenAI's
documentation on 2026-12-14. ``gpt-4o-transcribe`` is deprecated (shutdown 2027-02-26), so it is
not used. List fields go as ``languages[]`` / ``keywords[]``, the way OpenAI's own SDK sends them.

The key is the one the owner already gave the OpenAI provider (owner's choice C1); it travels only
in the ``Authorization`` header. OpenAI returns no confidence for this model: the transcript says
1.0, so the «unsure» note never shows for OpenAI text."""

from __future__ import annotations

from collections.abc import Sequence

import httpx2

from app.voice.base import LANGUAGE_OF, Transcript, VoiceError, http_send, response_json

URL = "https://api.openai.com/v1/audio/transcriptions"
MODEL = "gpt-transcribe"
TIMEOUT_S = 30.0
SERVICE = "OpenAI"


class OpenAISpeech:
    def __init__(self, api_key: str, http: httpx2.AsyncClient | None = None) -> None:
        self._key = api_key
        self._http = http

    async def transcribe(self, wav: bytes, locales: Sequence[str], phrases: Sequence[str] = ()) -> Transcript:
        fields: list[tuple[str, tuple[None, str]]] = [("model", (None, MODEL))]
        fields += [
            ("languages[]", (None, LANGUAGE_OF[locale])) for locale in locales if locale in LANGUAGE_OF
        ]
        # keywords may not hold < > or line breaks: such a request is rejected as a whole
        clean = [p for p in phrases if not any(c in p for c in "<>\r\n")]
        fields += [("keywords[]", (None, p)) for p in clean]
        try:
            response = await self._send(wav, fields)
        except VoiceError as exc:
            if exc.code != "voice_rejected" or not clean:
                raise
            # like Azure (F-11): a rejected hint list is retried once without it
            response = await self._send(wav, [f for f in fields if f[0] != "keywords[]"])
            clean = []
        body = response_json(response, SERVICE)
        if not isinstance(body, dict):
            raise VoiceError("voice_unavailable", "OpenAI sent an unreadable answer", 502)
        text = str(body.get("text") or "").strip()
        detected = [str(item.get("code")) for item in body.get("languages") or [] if isinstance(item, dict)]
        wanted = [LANGUAGE_OF[locale] for locale in locales if locale in LANGUAGE_OF]
        language = next(
            (code for code in detected if code in wanted), wanted[0] if len(wanted) == 1 else None
        )
        return Transcript(
            text=text,
            language=language if text else None,
            confidence=1.0 if text else 0.0,
            duration_s=0.0,
            hints_used=bool(clean),
        )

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
            headers={"Authorization": f"Bearer {self._key}", "User-Agent": "JARVIS"},
            files=files,
        )
