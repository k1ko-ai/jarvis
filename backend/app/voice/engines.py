"""Builds the OpenAI and ElevenLabs recognisers (Phase 3V-2, D-30). Azure keeps its own factory
because it also speaks."""

from __future__ import annotations

import httpx2

from app.voice.base import SttService
from app.voice.elevenlabs_stt import ElevenLabsSpeech
from app.voice.openai_stt import OpenAISpeech


def build_stt(engine: str, api_key: str, http: httpx2.AsyncClient | None = None) -> SttService:
    if engine == "openai":
        return OpenAISpeech(api_key, http)
    if engine == "elevenlabs":
        return ElevenLabsSpeech(api_key, http)
    raise ValueError(f"unknown recognition engine {engine!r}")
