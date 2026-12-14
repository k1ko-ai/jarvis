"""Azure Speech over REST (Phase 3V step 0, checked against Microsoft's documentation on
2026-12-13): fast transcription with language identification among ru-RU, uz-UZ, en-US;
neural text to speech as MP3; the voice list as the connection test.

The key goes only in the ``Ocp-Apim-Subscription-Key`` header, never in a URL or the log.
The region becomes part of a host name, so it must match ``REGION_RE``."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import replace
from typing import Any
from xml.sax.saxutils import escape, quoteattr

import httpx2

from app.voice.base import LANGUAGE_OF, Transcript, VoiceError

REGION_RE = re.compile(r"^[a-z0-9]{2,30}$")
VOICE_RE = re.compile(r"^[a-z]{2}-[A-Z]{2}-[A-Za-z]{2,40}Neural$")
STT_API_VERSION = "2025-10-15"
TTS_FORMAT = "audio-24khz-48kbitrate-mono-mp3"
TIMEOUT_S = 30.0
# F-13: tags such as "Cnoise unknown pn ame" sometimes come back inside Russian text (seen with a
# phrase list on iPhone). They are cut out of ru/uz text only: in English "noise" and "unknown" are words.
SERVICE_TAG_RE = re.compile(r"(?<!\w)[<\[]?(?:c?noise|unknown|pn|ame)[>\]]?(?!\w)[.,!?;:]?", re.IGNORECASE)


def check_region(region: str) -> str:
    if not REGION_RE.fullmatch(region):
        raise VoiceError("validation_error", "Region must be an Azure region name such as eastus", 422)
    return region


class AzureSpeech:
    def __init__(self, api_key: str, region: str, http: httpx2.AsyncClient | None = None) -> None:
        self._key = api_key
        self._region = check_region(region)
        self._http = http

    # ------------------------------------------------------------------ urls

    @property
    def stt_url(self) -> str:
        return (
            f"https://{self._region}.api.cognitive.microsoft.com/speechtotext/transcriptions:transcribe"
            f"?api-version={STT_API_VERSION}"
        )

    @property
    def tts_url(self) -> str:
        return f"https://{self._region}.tts.speech.microsoft.com/cognitiveservices/v1"

    @property
    def voices_url(self) -> str:
        return f"https://{self._region}.tts.speech.microsoft.com/cognitiveservices/voices/list"

    # ------------------------------------------------------------------ calls

    async def transcribe(self, wav: bytes, locales: Sequence[str], phrases: Sequence[str] = ()) -> Transcript:
        """``phrases`` is the phrase list (F-11): words such as JARVIS that Azure should expect.
        Microsoft does not say which locales take one (uz-UZ is not listed), so when Azure
        rejects the request with a phrase list, it is sent once more without it."""
        try:
            return await self._transcribe(wav, locales, phrases)
        except VoiceError as exc:
            if not phrases or exc.code != "voice_rejected":
                raise
            return await self._transcribe(wav, locales, ())

    async def _transcribe(self, wav: bytes, locales: Sequence[str], phrases: Sequence[str]) -> Transcript:
        body: dict[str, Any] = {"locales": list(locales), "profanityFilterMode": "None"}
        if phrases:
            body["phraseList"] = {"phrases": list(phrases)}
        definition = json.dumps(body, ensure_ascii=False)
        response = await self._send(
            "POST",
            self.stt_url,
            files={"audio": ("audio.wav", wav, "audio/wav")},
            data={"definition": definition},
        )
        result = replace(parse_transcription(_json(response)), hints_used=bool(phrases))
        if "en-US" not in locales:
            result = replace(result, text=strip_service_tags(result.text))
        return result

    async def speak(self, text: str, language: str, voice: str) -> bytes:
        if not VOICE_RE.fullmatch(voice):
            raise VoiceError("validation_error", "Unknown voice name", 422)
        locale = voice[:5]
        ssml = (
            f"<speak version='1.0' xml:lang={quoteattr(locale)}>"
            f"<voice name={quoteattr(voice)}>{escape(text)}</voice></speak>"
        )
        response = await self._send(
            "POST",
            self.tts_url,
            content=ssml.encode("utf-8"),
            headers={
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": TTS_FORMAT,
            },
        )
        return response.content

    async def voice_count(self) -> int:
        body = _json(await self._send("GET", self.voices_url))
        return len(body) if isinstance(body, list) else 0

    # ------------------------------------------------------------------ http

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx2.Response:
        headers = {"Ocp-Apim-Subscription-Key": self._key, "User-Agent": "JARVIS"}
        headers.update(kwargs.pop("headers", {}))
        client = self._http or httpx2.AsyncClient(timeout=TIMEOUT_S)
        try:
            response = await client.request(method, url, headers=headers, timeout=TIMEOUT_S, **kwargs)
        except httpx2.TimeoutException:
            raise VoiceError("voice_timeout", "Azure Speech did not answer in time", 504) from None
        except httpx2.HTTPError:
            raise VoiceError("voice_unavailable", "Azure Speech cannot be reached", 502) from None
        finally:
            if self._http is None:
                await client.aclose()
        if response.status_code in (401, 403):
            raise VoiceError("voice_auth", "Azure Speech refused the key or region", 502)
        if response.status_code == 429:
            raise VoiceError("voice_rate_limited", "Azure Speech asks to slow down", 429)
        if response.status_code == 400:
            raise VoiceError("voice_rejected", "Azure Speech rejected the request (HTTP 400)", 502)
        if response.status_code >= 400:
            raise VoiceError(
                "voice_unavailable", f"Azure Speech answered with HTTP {response.status_code}", 502
            )
        return response


def _json(response: httpx2.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        raise VoiceError("voice_unavailable", "Azure Speech sent an unreadable answer", 502) from None


def strip_service_tags(text: str) -> str:
    """F-13: drop Azure's noise/unknown tags from Russian or Uzbek text, tidy the spaces."""
    cleaned = re.sub(r"\s{2,}", " ", SERVICE_TAG_RE.sub(" ", text)).strip()
    return cleaned.lstrip(" ,.;:")


def parse_transcription(body: Any) -> Transcript:
    """Combined text; language and confidence weighted by how long each phrase lasted."""
    if not isinstance(body, dict):
        raise VoiceError("voice_unavailable", "Azure Speech sent an unreadable answer", 502)
    text = " ".join(
        str(p.get("text", "")).strip() for p in body.get("combinedPhrases") or [] if isinstance(p, dict)
    ).strip()
    weights: dict[str, float] = {}
    total = 0.0
    weighted_confidence = 0.0
    segments: list[tuple[float, float]] = []
    for phrase in body.get("phrases") or []:
        if not isinstance(phrase, dict):
            continue
        length = float(phrase.get("durationMilliseconds") or 0) or 1.0
        total += length
        weighted_confidence += length * float(phrase.get("confidence") or 0.0)
        segments.append((round(float(phrase.get("confidence") or 0.0), 2), round(length / 1000, 1)))
        locale = str(phrase.get("locale") or "")
        weights[locale] = weights.get(locale, 0.0) + length
    language = LANGUAGE_OF.get(max(weights, key=lambda k: weights[k])) if weights else None
    confidence = round(weighted_confidence / total, 3) if total and text else 0.0
    duration = float(body.get("durationMilliseconds") or 0) / 1000
    return Transcript(
        text=text, language=language, confidence=confidence, duration_s=duration, segments=tuple(segments)
    )


def build_speech(api_key: str, region: str, http: httpx2.AsyncClient | None = None) -> AzureSpeech:
    return AzureSpeech(api_key, region, http)
