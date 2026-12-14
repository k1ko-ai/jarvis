"""Azure Speech REST contract (Phase 3V step 0): URLs, headers and bodies we send, answers we
parse, errors we map. Response samples follow Microsoft's fast transcription documentation."""

from __future__ import annotations

import json

import httpx2
import pytest

from app.voice.azure import STT_API_VERSION, TTS_FORMAT, AzureSpeech, parse_transcription
from app.voice.base import VoiceError
from tests.llm_wire import Wire

KEY = "SYNTHETIC-azure-contract-key-0a1b2c3d"
WAV = b"RIFF....WAVEfmt fake"

FAST_TRANSCRIPTION = {
    "durationMilliseconds": 2400,
    "combinedPhrases": [{"text": "Salom, qalaysan?"}],
    "phrases": [
        {
            "offsetMilliseconds": 80,
            "durationMilliseconds": 1600,
            "text": "Salom,",
            "words": [],
            "locale": "uz-UZ",
            "confidence": 0.81,
        },
        {
            "offsetMilliseconds": 1700,
            "durationMilliseconds": 400,
            "text": "qalaysan?",
            "words": [],
            "locale": "uz-UZ",
            "confidence": 0.61,
        },
    ],
}


async def test_transcribe_sends_key_in_header_and_locales_in_definition() -> None:
    wire = Wire(httpx2.Response(200, json=FAST_TRANSCRIPTION))
    speech = AzureSpeech(KEY, "westeurope", wire.client())
    result = await speech.transcribe(WAV, ["ru-RU", "uz-UZ", "en-US"])

    request = wire.requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://westeurope.api.cognitive.microsoft.com/speechtotext/transcriptions:transcribe"
        f"?api-version={STT_API_VERSION}"
    )
    assert request.headers["Ocp-Apim-Subscription-Key"] == KEY
    assert KEY not in str(request.url)
    body = request.content.decode("utf-8", "replace")
    assert 'name="audio"' in body and 'name="definition"' in body
    definition = body.split('name="definition"', 1)[1].split("\r\n\r\n", 1)[1].split("\r\n--", 1)[0]
    assert json.loads(definition) == {"locales": ["ru-RU", "uz-UZ", "en-US"], "profanityFilterMode": "None"}
    assert result.text == "Salom, qalaysan?"
    assert result.language == "uz"
    assert result.confidence == pytest.approx((1600 * 0.81 + 400 * 0.61) / 2000, abs=1e-3)
    assert result.duration_s == 2.4


def _definition(request: httpx2.Request) -> dict[str, object]:
    body = request.content.decode("utf-8")
    return json.loads(body.split('name="definition"', 1)[1].split("\r\n\r\n", 1)[1].split("\r\n--", 1)[0])


async def test_phrase_list_goes_in_the_definition() -> None:
    wire = Wire(httpx2.Response(200, json=FAST_TRANSCRIPTION))
    await AzureSpeech(KEY, "eastus", wire.client()).transcribe(WAV, ["ru-RU"], ["JARVIS", "Жарвис"])
    assert _definition(wire.requests[0]) == {
        "locales": ["ru-RU"],
        "profanityFilterMode": "None",
        "phraseList": {"phrases": ["JARVIS", "Жарвис"]},
    }


async def test_a_rejected_phrase_list_is_retried_once_without_it() -> None:
    """Microsoft does not list which locales take a phrase list (uz-UZ is not named)."""
    wire = Wire(httpx2.Response(400, json={"error": "bad"}), httpx2.Response(200, json=FAST_TRANSCRIPTION))
    result = await AzureSpeech(KEY, "eastus", wire.client()).transcribe(WAV, ["uz-UZ"], ["JARVIS"])
    assert result.text == "Salom, qalaysan?"
    assert "phraseList" in _definition(wire.requests[0])
    assert "phraseList" not in _definition(wire.requests[1])
    assert result.hints_used is False  # the audit shows the answer came without hints


async def test_each_heard_phrase_reports_confidence_and_length_for_the_audit() -> None:
    wire = Wire(httpx2.Response(200, json=FAST_TRANSCRIPTION))
    result = await AzureSpeech(KEY, "eastus", wire.client()).transcribe(WAV, ["uz-UZ"], ["Jarvis"])
    assert result.segments == ((0.81, 1.6), (0.61, 0.4))
    assert result.hints_used is True


async def test_a_bad_request_without_a_phrase_list_is_not_retried() -> None:
    wire = Wire(httpx2.Response(400, json={"error": "bad"}))
    with pytest.raises(VoiceError) as caught:
        await AzureSpeech(KEY, "eastus", wire.client()).transcribe(WAV, ["ru-RU"])
    assert caught.value.code == "voice_rejected"
    assert len(wire.requests) == 1


@pytest.mark.parametrize(
    ("heard", "clean"),
    [
        (
            "Cnoise pn ame Джарис pn ame привет как дела? Расскажи мне сегодня",
            "Джарис привет как дела? Расскажи мне сегодня",
        ),
        ("Cnoise unknown pn ame Привет, Джарвис", "Привет, Джарвис"),
        ("<noise> Salom, [unknown] qalaysan?", "Salom, qalaysan?"),
        ("Привет, как дела?", "Привет, как дела?"),  # nothing to cut: the text is untouched
        ("Виза DREAMS, Visa и JARVIS", "Виза DREAMS, Visa и JARVIS"),  # Latin words that matter stay
    ],
)
async def test_noise_tags_are_cut_from_russian_and_uzbek_text(heard: str, clean: str) -> None:
    """F-13: tags like «Cnoise unknown pn ame» came back inside Russian text on the owner's iPhone."""
    answer = {"durationMilliseconds": 3000, "combinedPhrases": [{"text": heard}], "phrases": []}
    for locale in ("ru-RU", "uz-UZ"):
        wire = Wire(httpx2.Response(200, json=answer))
        result = await AzureSpeech(KEY, "eastus", wire.client()).transcribe(WAV, [locale])
        assert result.text == clean


async def test_english_keeps_the_words_noise_and_unknown() -> None:
    answer = {
        "durationMilliseconds": 2000,
        "combinedPhrases": [{"text": "The noise source is unknown"}],
        "phrases": [],
    }
    wire = Wire(httpx2.Response(200, json=answer))
    result = await AzureSpeech(KEY, "eastus", wire.client()).transcribe(WAV, ["en-US"])
    assert result.text == "The noise source is unknown"


def test_silence_gives_empty_text_and_zero_confidence() -> None:
    result = parse_transcription({"durationMilliseconds": 1000, "combinedPhrases": [], "phrases": []})
    assert (result.text, result.language, result.confidence) == ("", None, 0.0)


async def test_speak_sends_ssml_with_the_voice_and_asks_for_mp3() -> None:
    wire = Wire(httpx2.Response(200, content=b"ID3mp3"))
    speech = AzureSpeech(KEY, "swedencentral", wire.client())
    audio = await speech.speak("Цена < 5 & «скидка»", "ru", "ru-RU-DmitryNeural")

    request = wire.requests[0]
    assert str(request.url) == "https://swedencentral.tts.speech.microsoft.com/cognitiveservices/v1"
    assert request.headers["Content-Type"] == "application/ssml+xml"
    assert request.headers["X-Microsoft-OutputFormat"] == TTS_FORMAT
    assert request.headers["Ocp-Apim-Subscription-Key"] == KEY
    ssml = request.content.decode("utf-8")
    assert '<voice name="ru-RU-DmitryNeural">' in ssml and 'xml:lang="ru-RU"' in ssml
    assert "Цена &lt; 5 &amp; «скидка»" in ssml  # the reply cannot inject SSML
    assert audio == b"ID3mp3"


async def test_voice_list_is_the_connection_test() -> None:
    wire = Wire(
        httpx2.Response(200, json=[{"ShortName": "uz-UZ-SardorNeural"}, {"ShortName": "ru-RU-DmitryNeural"}])
    )
    assert await AzureSpeech(KEY, "westeurope", wire.client()).voice_count() == 2
    assert (
        str(wire.requests[0].url)
        == "https://westeurope.tts.speech.microsoft.com/cognitiveservices/voices/list"
    )


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx2.Response(401, json={"error": "denied"}), "voice_auth"),
        (httpx2.Response(403, json={"error": "denied"}), "voice_auth"),
        (httpx2.Response(429, json={"error": "slow"}), "voice_rate_limited"),
        (httpx2.Response(500, text="oops"), "voice_unavailable"),
        (httpx2.Response(200, text="not json"), "voice_unavailable"),
        (httpx2.ConnectError("no network"), "voice_unavailable"),
        (httpx2.ReadTimeout("slow"), "voice_timeout"),
    ],
)
async def test_errors_map_to_voice_codes_without_the_key(response: object, code: str) -> None:
    wire = Wire(response)  # type: ignore[arg-type]
    with pytest.raises(VoiceError) as caught:
        await AzureSpeech(KEY, "westeurope", wire.client()).transcribe(WAV, ["ru-RU"])
    assert caught.value.code == code
    assert KEY not in caught.value.message


@pytest.mark.parametrize("region", ["westeurope.evil.com", "west europe", "x", "WestEurope", "a/b"])
def test_a_region_cannot_change_the_host(region: str) -> None:
    with pytest.raises(VoiceError):
        AzureSpeech(KEY, region)


async def test_an_unknown_voice_name_is_refused_before_any_request() -> None:
    wire = Wire()
    with pytest.raises(VoiceError):
        await AzureSpeech(KEY, "westeurope", wire.client()).speak("text", "ru", "ru-RU-Dmitry'/><x")
    assert wire.requests == []
