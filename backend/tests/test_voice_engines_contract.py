"""OpenAI and ElevenLabs recognition contracts (Phase 3V-2, D-30): URLs, headers and form fields we
send, answers we parse, errors we map. Shapes follow the providers' documentation of 2026-12-14."""

from __future__ import annotations

import math

import httpx2
import pytest

from app.voice.base import VoiceError
from app.voice.elevenlabs_stt import ElevenLabsSpeech, keyterm_ok, parse_scribe
from app.voice.engines import build_stt
from app.voice.openai_stt import OpenAISpeech
from tests.llm_wire import Wire

KEY = "SYNTHETIC-engine-contract-key-9f8e7d6c"
WAV = b"RIFF....WAVEfmt fake"


def fields(request: httpx2.Request) -> list[tuple[str, str]]:
    """(name, value) of every text part of a multipart body, in order; the file part is skipped."""
    body = request.content.decode("utf-8", "replace")
    boundary = request.headers["content-type"].split("boundary=", 1)[1]
    found = []
    for part in body.split(f"--{boundary}")[1:-1]:
        head, _, value = part.partition("\r\n\r\n")
        name = head.split('name="', 1)[1].split('"', 1)[0]
        if "filename=" not in head:
            found.append((name, value.rstrip("\r\n")))
    return found


# ---------------------------------------------------------------- OpenAI


async def test_openai_sends_model_language_and_keywords_with_key_in_header() -> None:
    wire = Wire(httpx2.Response(200, json={"text": "Jarvis, salom!", "languages": [{"code": "uz"}]}))
    result = await OpenAISpeech(KEY, wire.client()).transcribe(WAV, ["uz-UZ"], ["Jarvis", "DREAMS"])

    request = wire.requests[0]
    assert str(request.url) == "https://api.openai.com/v1/audio/transcriptions"
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request.url)
    assert fields(request) == [
        ("model", "gpt-transcribe"),
        ("languages[]", "uz"),
        ("keywords[]", "Jarvis"),
        ("keywords[]", "DREAMS"),
    ]
    assert 'name="file"; filename="audio.wav"' in request.content.decode("utf-8", "replace")
    assert (result.text, result.language, result.confidence, result.hints_used) == (
        "Jarvis, salom!",
        "uz",
        1.0,
        True,
    )


async def test_openai_drops_keywords_it_would_reject_and_retries_once_without_hints() -> None:
    wire = Wire(
        httpx2.Response(400, json={"error": {"message": "bad keywords"}}),
        httpx2.Response(200, json={"text": "Привет", "languages": []}),
    )
    result = await OpenAISpeech(KEY, wire.client()).transcribe(WAV, ["ru-RU"], ["<tag>", "Жарвис"])
    assert ("keywords[]", "<tag>") not in fields(wire.requests[0])
    assert ("keywords[]", "Жарвис") in fields(wire.requests[0])
    assert all(name != "keywords[]" for name, _ in fields(wire.requests[1]))
    assert (result.text, result.language, result.hints_used) == ("Привет", "ru", False)


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "voice_auth"), (429, "voice_rate_limited"), (500, "voice_unavailable"), (400, "voice_rejected")],
)
async def test_openai_errors_map_to_stable_codes(status: int, code: str) -> None:
    wire = Wire(httpx2.Response(status, json={"error": {"message": "x"}}))
    with pytest.raises(VoiceError) as caught:
        await OpenAISpeech(KEY, wire.client()).transcribe(WAV, ["en-US"])
    assert caught.value.code == code
    assert KEY not in caught.value.message


async def test_openai_silence_is_empty_text_with_no_language() -> None:
    wire = Wire(httpx2.Response(200, json={"text": "", "languages": []}))
    result = await OpenAISpeech(KEY, wire.client()).transcribe(WAV, ["en-US"])
    assert (result.text, result.language, result.confidence) == ("", None, 0.0)


# ---------------------------------------------------------------- ElevenLabs

SCRIBE = {
    "language_code": "uzb",
    "language_probability": 0.97,
    "text": "Jarvis, salom",
    "audio_duration_secs": 1.6,
    "words": [
        {"text": "Jarvis,", "type": "word", "logprob": math.log(0.9), "start": 0.1, "end": 0.6},
        {"text": " ", "type": "spacing", "logprob": 0.0},
        {"text": "salom", "type": "word", "logprob": math.log(0.7), "start": 0.7, "end": 1.2},
    ],
}


async def test_elevenlabs_sends_scribe_v3_language_and_keyterms_with_key_in_header() -> None:
    wire = Wire(httpx2.Response(200, json=SCRIBE))
    result = await ElevenLabsSpeech(KEY, wire.client()).transcribe(WAV, ["uz-UZ"], ["Jarvis", "DREAMS"])

    request = wire.requests[0]
    assert str(request.url) == "https://api.elevenlabs.io/v1/speech-to-text"
    assert request.headers["xi-api-key"] == KEY
    assert KEY not in str(request.url)
    assert fields(request) == [
        ("model_id", "scribe_v3"),
        ("tag_audio_events", "false"),
        ("language_code", "uzb"),
        ("keyterms", "Jarvis"),
        ("keyterms", "DREAMS"),
    ]
    assert result.text == "Jarvis, salom"
    assert result.language == "uz"
    assert result.confidence == pytest.approx(0.8, abs=1e-3)  # mean of the words, spacing skipped
    assert result.duration_s == 1.6
    assert result.hints_used is True


def test_keyterms_follow_elevenlabs_limits() -> None:
    assert keyterm_ok("Jarvis")
    assert not keyterm_ok("a" * 51)
    assert not keyterm_ok("one two three four five six")
    assert not keyterm_ok("[tag]")


async def test_elevenlabs_retries_once_without_keyterms_when_rejected() -> None:
    wire = Wire(httpx2.Response(422, json={"detail": [{"msg": "bad"}]}), httpx2.Response(200, json=SCRIBE))
    result = await ElevenLabsSpeech(KEY, wire.client()).transcribe(WAV, ["uz-UZ"], ["Jarvis"])
    assert ("keyterms", "Jarvis") in fields(wire.requests[0])
    assert all(name != "keyterms" for name, _ in fields(wire.requests[1]))
    assert result.hints_used is False


async def test_elevenlabs_guesses_the_language_when_several_are_allowed() -> None:
    wire = Wire(httpx2.Response(200, json=SCRIBE))
    await ElevenLabsSpeech(KEY, wire.client()).transcribe(WAV, ["ru-RU", "uz-UZ"])
    assert all(name != "language_code" for name, _ in fields(wire.requests[0]))


@pytest.mark.parametrize(
    ("code", "language"),
    [("rus", "ru"), ("uzb", "uz"), ("eng", "en"), ("tur", "uz"), ("kaz", "uz"), ("aze", "uz")],
)
def test_scribe_finds_only_ru_uz_en_and_a_neighbour_is_uzbek(code: str, language: str) -> None:
    # D-35: only ru / uz / en are allowed; Turkish, Kazakh, Azerbaijani… are taken as Uzbek
    assert parse_scribe({"language_code": code, "text": "SYNTHETIC", "words": []}).language == language


def test_scribe_silence_is_empty_and_unreadable_answers_are_errors() -> None:
    empty = parse_scribe({"language_code": "eng", "text": "", "words": []})
    assert (empty.text, empty.language, empty.confidence) == ("", None, 0.0)
    with pytest.raises(VoiceError):
        parse_scribe(["not", "an", "object"])


def test_build_stt_knows_only_the_two_engines() -> None:
    assert isinstance(build_stt("openai", KEY), OpenAISpeech)
    assert isinstance(build_stt("elevenlabs", KEY), ElevenLabsSpeech)
    with pytest.raises(ValueError, match="unknown"):
        build_stt("azure", KEY)


# F-17: a valid ElevenLabs key without the Speech to Text permission answered 401, and the owner saw
# «Azure Speech не принял ключ или регион». It now has its own code, and a plain bad key stays voice_auth.
@pytest.mark.parametrize(
    ("detail", "code"),
    [
        (
            {
                "type": "authentication_error",
                "code": "unauthorized",
                "message": "The API key you used is missing the permission speech_to_text"
                " to execute this operation.",
                "status": "missing_permissions",
            },
            "voice_permission",
        ),
        ({"status": "invalid_api_key", "message": "Invalid API key"}, "voice_auth"),
        ("Unauthorized", "voice_auth"),
    ],
)
async def test_elevenlabs_401_tells_a_missing_permission_from_a_bad_key(detail: object, code: str) -> None:
    wire = Wire(httpx2.Response(401, json={"detail": detail}))
    with pytest.raises(VoiceError) as caught:
        await ElevenLabsSpeech(KEY, wire.client()).transcribe(WAV, ["ru-RU"])
    assert caught.value.code == code
    assert KEY not in caught.value.message
    assert len(wire.requests) == 1  # no retry without keyterms: that only helps a rejected request


async def test_a_401_that_is_not_json_is_a_refused_key() -> None:
    wire = Wire(httpx2.Response(401, text="<html>denied</html>"))
    with pytest.raises(VoiceError) as caught:
        await ElevenLabsSpeech(KEY, wire.client()).transcribe(WAV, ["ru-RU"])
    assert caught.value.code == "voice_auth"


# F-18: OpenAI's «no credits» was shown as «asks to wait». The real answers (14.12, bodies trimmed):
# OpenAI 429 {"error": {"type": "insufficient_quota", "code": "credit_balance_exhausted"}}.
@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"error": {"type": "insufficient_quota", "code": "credit_balance_exhausted"}}, "voice_no_credit"),
        ({"error": {"type": "insufficient_quota", "code": "insufficient_quota"}}, "voice_no_credit"),
        ({"error": {"type": "requests", "code": "rate_limit_exceeded"}}, "voice_rate_limited"),
    ],
)
async def test_openai_429_tells_no_money_from_a_request_limit(body: object, code: str) -> None:
    wire = Wire(httpx2.Response(429, json=body))
    with pytest.raises(VoiceError) as caught:
        await OpenAISpeech(KEY, wire.client()).transcribe(WAV, ["en-US"])
    assert caught.value.code == code


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (
            401,
            {"detail": {"status": "quota_exceeded", "message": "This request exceeds your quota"}},
            "voice_no_credit",
        ),
        (402, {"detail": {"status": "payment_required"}}, "voice_no_credit"),
        (429, {"detail": {"status": "too_many_concurrent_requests"}}, "voice_rate_limited"),
    ],
)
async def test_elevenlabs_no_money_and_request_limit(status: int, body: object, code: str) -> None:
    wire = Wire(httpx2.Response(status, json=body))
    with pytest.raises(VoiceError) as caught:
        await ElevenLabsSpeech(KEY, wire.client()).transcribe(WAV, ["ru-RU"])
    assert caught.value.code == code
