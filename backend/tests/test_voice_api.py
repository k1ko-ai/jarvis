"""Phase 3V voice API with a fake speech service: recognition, speech, errors, the monthly
limit, tasks by voice, Emergency Stop, client-data workspaces and privacy (acceptance 2, 5, 6)."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import tempfile
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.llm.fake import FakeTurn
from app.llm.types import ToolCall
from app.main import create_app
from app.platform.secrets import MemorySecretStore
from app.voice.base import Transcript, VoiceError
from app.voice.fake import FAKE_MP3, FakeSpeechFactory, FakeSttFactory
from tests.chat_helpers import (
    SYNTHETIC_KEY,
    ScriptedFactory,
    add_provider,
    new_conversation,
    send,
    set_role,
    setup_chat,
    wait_reply,
)
from tests.conftest import TEST_PIN, Device, FakeClock, make_settings, pair_device, ws_headers

SYNTHETIC_AZURE_KEY = "SYNTHETIC-azure-speech-key-7f3a9c1e5b"
SPOKEN_TEXT = "SYNTHETIC-spoken-phrase-4d2e"


def make_wav(seconds: float, rate: int = 16_000, channels: int = 1) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x01\x00" * int(rate * seconds) * channels)
    return buffer.getvalue()


@pytest.fixture
def speech() -> FakeSpeechFactory:
    return FakeSpeechFactory()


@pytest.fixture
def stt() -> FakeSttFactory:
    return FakeSttFactory()


@pytest.fixture
def factory() -> ScriptedFactory:
    return ScriptedFactory()


@pytest.fixture
def secrets() -> MemorySecretStore:
    return MemorySecretStore()


@pytest.fixture
def app_client(
    data_dir: Path,
    clock: FakeClock,
    factory: ScriptedFactory,
    secrets: MemorySecretStore,
    speech: FakeSpeechFactory,
    stt: FakeSttFactory,
) -> Iterator[TestClient]:
    app = create_app(
        make_settings(data_dir),
        secret_store=secrets,
        clock=clock,
        provider_factory=factory,
        speech_factory=speech,
        stt_factory=stt,
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def me(app_client: TestClient) -> Device:
    return pair_device(app_client, "Laptop")


@pytest.fixture
def ws_id(app_client: TestClient, me: Device) -> str:
    items = app_client.get("/api/v1/workspaces", headers=me.headers).json()["items"]
    return str(next(w["id"] for w in items if w["kind"] == "personal"))


def with_key(client: TestClient, me: Device) -> None:
    assert (
        client.put("/api/v1/voice/key", json={"value": SYNTHETIC_AZURE_KEY}, headers=me.headers).status_code
        == 204
    )


def transcribe(client: TestClient, me: Device, ws_id: str, audio: bytes, **params: str) -> Any:
    return client.post(
        "/api/v1/voice/transcribe",
        content=audio,
        params=params,
        headers={**ws_headers(me, ws_id), "Content-Type": "audio/wav"},
    )


def assistant_message(client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory, text: str) -> str:
    setup_chat(client, me, with_backup=False)
    factory.scripts["primary"].append(FakeTurn(text=text))
    conversation = new_conversation(client, me, ws_id)
    posted = send(client, me, ws_id, conversation, "Расскажи").json()
    reply = wait_reply(client, me, ws_id, conversation, posted["assistant_message_id"])
    return str(reply["id"])


# ---------------------------------------------------------------- recognition


def test_transcribe_returns_text_language_and_confidence(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory
) -> None:
    with_key(app_client, me)
    response = transcribe(app_client, me, ws_id, make_wav(1.5))
    assert response.status_code == 200, response.text
    assert response.json() == {
        "text": "Привет, JARVIS",
        "original": "Привет, JARVIS",
        "corrected": False,  # no «fast» model set up: the text stays as heard
        "engine": "azure",
        "language": "ru",
        "confidence": 0.92,
        "duration_s": 1.5,
    }
    assert speech.built == [(SYNTHETIC_AZURE_KEY, "eastus")]
    _name, (_size, locales) = speech.speech.calls[-1]
    assert locales == ("ru-RU", "uz-UZ", "en-US")


def test_a_chosen_language_is_the_only_candidate(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory
) -> None:
    with_key(app_client, me)
    assert transcribe(app_client, me, ws_id, make_wav(1), language="uz").status_code == 200
    assert speech.speech.calls[-1][1][1] == ("uz-UZ",)


def test_phrase_hints_are_per_language_and_only_the_chosen_one_is_sent(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory
) -> None:
    """F-11, F-12: each language has its own hint words; Russian hints made Uzbek worse."""
    with_key(app_client, me)
    transcribe(app_client, me, ws_id, make_wav(1), language="ru")
    assert speech.speech.phrases == ()  # F-13: no Russian hints by default
    transcribe(app_client, me, ws_id, make_wav(1), language="uz")
    assert speech.speech.phrases == ("Jarvis", "DREAMS", "viza")
    transcribe(app_client, me, ws_id, make_wav(1), language="en")
    assert speech.speech.phrases == ("JARVIS", "DREAMS", "visa")
    transcribe(app_client, me, ws_id, make_wav(1))  # auto: Azure guesses, so no language's hints
    assert speech.speech.phrases == ()

    put = app_client.put(
        "/api/v1/voice/settings",
        json={"phrases": {"uz": [" Jarvis ", "", "Toshkent", "Jarvis"]}},
        headers=me.headers,
    )
    assert put.status_code == 200
    assert put.json()["phrases"]["uz"] == ["Jarvis", "Toshkent"]
    assert put.json()["phrases"]["en"] == ["JARVIS", "DREAMS", "visa"]  # other languages kept
    transcribe(app_client, me, ws_id, make_wav(1), language="uz")
    assert speech.speech.phrases == ("Jarvis", "Toshkent")


@pytest.mark.parametrize(
    ("audio", "status", "code"),
    [
        (make_wav(61), 413, "audio_too_long"),
        (make_wav(1, rate=44_100), 422, "audio_invalid"),
        (make_wav(1, channels=2), 422, "audio_invalid"),
        (make_wav(0.1), 422, "audio_invalid"),
        (b"not a wav at all", 422, "audio_invalid"),
    ],
)
def test_bad_recordings_are_refused(
    app_client: TestClient,
    me: Device,
    ws_id: str,
    speech: FakeSpeechFactory,
    audio: bytes,
    status: int,
    code: str,
) -> None:
    with_key(app_client, me)
    response = transcribe(app_client, me, ws_id, audio)
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert speech.speech.calls == []


def test_an_upload_over_the_size_limit_is_refused(app_client: TestClient, me: Device, ws_id: str) -> None:
    with_key(app_client, me)
    response = transcribe(app_client, me, ws_id, b"\x00" * 2_000_001)
    assert (response.status_code, response.json()["error"]["code"]) == (413, "audio_too_long")


def test_without_a_key_voice_says_it_is_not_set_up(app_client: TestClient, me: Device, ws_id: str) -> None:
    response = transcribe(app_client, me, ws_id, make_wav(1))
    assert (response.status_code, response.json()["error"]["code"]) == (409, "voice_not_configured")


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (VoiceError("voice_unavailable", "down", 502), 502),
        (VoiceError("voice_timeout", "slow", 504), 504),
        (VoiceError("voice_auth", "bad key", 502), 502),
        (VoiceError("voice_rate_limited", "slow down", 429), 429),
    ],
)
def test_provider_errors_get_a_clear_code_and_text_chat_still_works(
    app_client: TestClient,
    me: Device,
    ws_id: str,
    speech: FakeSpeechFactory,
    factory: ScriptedFactory,
    error: VoiceError,
    status: int,
) -> None:
    with_key(app_client, me)
    speech.speech.error = error
    response = transcribe(app_client, me, ws_id, make_wav(1))
    assert (response.status_code, response.json()["error"]["code"]) == (status, error.code)
    message_id = assistant_message(app_client, me, ws_id, factory, "Текстовый чат работает.")
    assert message_id  # the text chat answered after the voice error


def test_emergency_stop_pauses_voice(app_client: TestClient, me: Device, ws_id: str) -> None:
    with_key(app_client, me)
    assert app_client.post("/api/v1/system/kill", headers=me.headers).status_code == 200
    response = transcribe(app_client, me, ws_id, make_wav(1))
    assert (response.status_code, response.json()["error"]["code"]) == (409, "kill_switch_active")
    app_client.post("/api/v1/system/resume", json={"pin": TEST_PIN}, headers=me.headers)


def test_voice_is_off_in_a_client_data_workspace(
    app_client: TestClient, me: Device, speech: FakeSpeechFactory
) -> None:
    with_key(app_client, me)
    created = app_client.post(
        "/api/v1/workspaces",
        json={"name": "Synthetic Visa LLC", "contains_client_pii": True},
        headers=me.headers,
    ).json()
    response = transcribe(app_client, me, created["id"], make_wav(1))
    assert (response.status_code, response.json()["error"]["code"]) == (403, "voice_disabled_for_client_data")
    assert speech.speech.calls == []


def test_voice_needs_a_session(app_client: TestClient, ws_id: str) -> None:
    response = app_client.post(
        "/api/v1/voice/transcribe", content=make_wav(1), headers={"X-Workspace-Id": ws_id}
    )
    assert response.status_code == 401


# ---------------------------------------------------------------- speech


def test_speak_reads_a_reply_without_markdown(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, factory: ScriptedFactory
) -> None:
    with_key(app_client, me)
    message_id = assistant_message(
        app_client,
        me,
        ws_id,
        factory,
        "## Итог\n\n**Готово.** См. [отчёт](https://example.com).\n\n| a | b |\n|---|---|\n| 1 | 2 |",
    )
    response = app_client.post(
        "/api/v1/voice/speak", json={"message_id": message_id}, headers=ws_headers(me, ws_id)
    )
    assert response.status_code == 200, response.text
    assert response.content == FAKE_MP3
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.headers["cache-control"] == "no-store"
    _name, (text, language, voice) = speech.speech.calls[-1]
    assert text == "Итог. Готово. См. отчёт."
    assert (language, voice) == ("ru", "ru-RU-DmitryNeural")


def test_speak_refuses_owner_messages_and_other_workspaces(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    with_key(app_client, me)
    assistant_id = assistant_message(app_client, me, ws_id, factory, "Ответ.")
    other = app_client.post("/api/v1/workspaces", json={"name": "Other"}, headers=me.headers).json()["id"]
    elsewhere = app_client.post(
        "/api/v1/voice/speak", json={"message_id": assistant_id}, headers=ws_headers(me, other)
    )
    assert elsewhere.status_code == 404
    items = app_client.get(
        f"/api/v1/conversations/{_conversation_of(app_client, me, ws_id)}/messages",
        headers=ws_headers(me, ws_id),
    ).json()["items"]
    owner_id = next(m["id"] for m in items if m["role"] == "user")
    mine = app_client.post(
        "/api/v1/voice/speak", json={"message_id": owner_id}, headers=ws_headers(me, ws_id)
    )
    assert mine.status_code == 404


def _conversation_of(client: TestClient, me: Device, ws_id: str) -> str:
    return str(client.get("/api/v1/conversations", headers=ws_headers(me, ws_id)).json()["items"][0]["id"])


# ---------------------------------------------------------------- the monthly limit (B7: $5)


def test_the_monthly_limit_stops_voice_and_usage_is_counted(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory
) -> None:
    with_key(app_client, me)
    assert transcribe(app_client, me, ws_id, make_wav(30)).status_code == 200
    usage = app_client.get("/api/v1/voice/settings", headers=me.headers).json()["usage"]
    assert usage["stt_seconds"] == 30.0 and usage["limit_usd"] == 5.0
    assert usage["cost_usd"] == pytest.approx(30 / 3600 * 1.0, abs=1e-4)
    # a limit below what has been spent: the next phrase is refused before reaching Azure
    put = app_client.put("/api/v1/voice/settings", json={"monthly_limit_usd": 0.001}, headers=me.headers)
    assert put.status_code == 200
    calls = len(speech.speech.calls)
    response = transcribe(app_client, me, ws_id, make_wav(5))
    assert (response.status_code, response.json()["error"]["code"]) == (429, "voice_limit_reached")
    assert len(speech.speech.calls) == calls


# ---------------------------------------------------------------- tasks by voice (acceptance 2)


def test_a_voice_message_creates_a_voice_task_and_recognition_alone_creates_nothing(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, factory: ScriptedFactory
) -> None:
    with_key(app_client, me)
    setup_chat(app_client, me, with_backup=False)
    speech.speech.transcript = Transcript("Создай задачу: позвонить в банк", "ru", 0.9, 2.0)
    recognised = transcribe(app_client, me, ws_id, make_wav(2)).json()["text"]
    assert app_client.get("/api/v1/tasks", headers=ws_headers(me, ws_id)).json()["items"] == []

    call = ToolCall(id="call_1", name="tasks.create", arguments={"title": "Позвонить в банк"})
    factory.scripts["primary"] += [FakeTurn(tool_calls=[call]), FakeTurn(text="Задача создана.")]
    conversation = new_conversation(app_client, me, ws_id)
    posted = send(app_client, me, ws_id, conversation, recognised, modality="voice").json()
    wait_reply(app_client, me, ws_id, conversation, posted["assistant_message_id"])

    tasks = app_client.get("/api/v1/tasks", headers=ws_headers(me, ws_id)).json()["items"]
    assert [(t["title"], t["origin"]) for t in tasks] == [("Позвонить в банк", "voice")]
    items = app_client.get(
        f"/api/v1/conversations/{conversation}/messages", headers=ws_headers(me, ws_id)
    ).json()["items"]
    assert next(m for m in items if m["role"] == "user")["modality"] == "voice"


def test_a_typed_message_still_creates_a_chat_task(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    call = ToolCall(id="call_1", name="tasks.create", arguments={"title": "Typed"})
    factory.scripts["primary"] += [FakeTurn(tool_calls=[call]), FakeTurn(text="Done.")]
    conversation = new_conversation(app_client, me, ws_id)
    posted = send(app_client, me, ws_id, conversation, "Создай задачу: Typed").json()
    wait_reply(app_client, me, ws_id, conversation, posted["assistant_message_id"])
    tasks = app_client.get("/api/v1/tasks", headers=ws_headers(me, ws_id)).json()["items"]
    assert [t["origin"] for t in tasks] == ["chat"]


# ---------------------------------------------------------------- settings, key, test


def test_the_key_is_write_only_and_never_stored_outside_the_secret_store(
    app_client: TestClient, me: Device, secrets: MemorySecretStore, data_dir: Path
) -> None:
    with_key(app_client, me)
    assert secrets.get("voice.azure.api_key") == SYNTHETIC_AZURE_KEY
    settings = app_client.get("/api/v1/voice/settings", headers=me.headers)
    assert settings.json()["key_set"] is True and SYNTHETIC_AZURE_KEY not in settings.text
    for path in data_dir.rglob("*"):
        if path.is_file() and path.suffix in (".db", ".log", ".jsonl", ".txt"):
            assert SYNTHETIC_AZURE_KEY.encode() not in path.read_bytes(), path
    assert app_client.delete("/api/v1/voice/key", headers=me.headers).status_code == 204
    assert app_client.get("/api/v1/voice/settings", headers=me.headers).json()["key_set"] is False


@pytest.mark.parametrize(
    "body",
    [
        {"region": "westeurope.evil.com/x"},
        {"region": "West Europe"},
        {"languages": ["de-DE"]},
        {"voices": {"ru": "en-US-GuyNeural"}},
        {"voices": {"uz": "uz-UZ-Madina"}},
        {"monthly_limit_usd": -1},
        {"phrases": ["JARVIS"]},
        {"phrases": {"de": ["JARVIS"]}},
        {"phrases": {"ru": ["x" * 51]}},
        {"phrases": {"ru": ["a\nb"]}},
        {"phrases": {"uz": [f"w{i}" for i in range(101)]}},
    ],
)
def test_bad_settings_are_refused(app_client: TestClient, me: Device, body: dict[str, object]) -> None:
    response = app_client.put("/api/v1/voice/settings", json=body, headers=me.headers)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")


def test_settings_change_voices_and_region(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory
) -> None:
    with_key(app_client, me)
    put = app_client.put(
        "/api/v1/voice/settings",
        json={"region": "swedencentral", "voices": {"uz": "uz-UZ-MadinaNeural"}},
        headers=me.headers,
    )
    assert put.status_code == 200
    assert (
        put.json()["voices"]["uz"] == "uz-UZ-MadinaNeural"
        and put.json()["voices"]["ru"] == "ru-RU-DmitryNeural"
    )
    transcribe(app_client, me, ws_id, make_wav(1))
    assert speech.built[-1] == (SYNTHETIC_AZURE_KEY, "swedencentral")


def test_connection_test_checks_voices_and_recognition(
    app_client: TestClient, me: Device, speech: FakeSpeechFactory
) -> None:
    with_key(app_client, me)
    ok = app_client.post("/api/v1/voice/test", headers=me.headers).json()
    assert ok["ok"] is True and ok["voices"] == 3
    assert [c[0] for c in speech.speech.calls] == ["voices", "transcribe"]
    # V-1: one locale only. With all three Azure tries to identify the language of the
    # silence and answers 422 «No language was identified».
    assert speech.speech.calls[1][1][1] == ("ru-RU",)
    speech.speech.error = VoiceError("voice_auth", "Azure Speech refused the key or region", 502)
    failed = app_client.post("/api/v1/voice/test", headers=me.headers).json()
    assert failed["ok"] is False and failed["step"] == "voices" and failed["error"]["code"] == "voice_auth"


def test_preview_speaks_a_sample_in_the_chosen_voice(
    app_client: TestClient, me: Device, speech: FakeSpeechFactory
) -> None:
    body = {"language": "uz", "voice": "uz-UZ-MadinaNeural"}
    sample = "Assalomu alaykum, men JARVIS. Mening ovozim shunday."
    assert app_client.post("/api/v1/voice/preview", json=body, headers=me.headers).status_code == 409
    with_key(app_client, me)
    response = app_client.post("/api/v1/voice/preview", json=body, headers=me.headers)
    assert response.status_code == 200 and response.content == FAKE_MP3
    assert speech.speech.calls[-1][1] == (sample, "uz", "uz-UZ-MadinaNeural")
    # The voice is checked before anything goes to Azure, and the saved voice stays as it was.
    bad = {"language": "uz", "voice": "ru-RU-DmitryNeural"}
    assert app_client.post("/api/v1/voice/preview", json=bad, headers=me.headers).status_code == 422
    settings = app_client.get("/api/v1/voice/settings", headers=me.headers).json()
    assert settings["voices"]["uz"] == "uz-UZ-SardorNeural"
    assert settings["usage"]["tts_chars"] == len(sample)


# ---------------------------------------------------------------- privacy (acceptance 6)


def test_audio_and_text_leave_no_trace_on_disk_or_in_logs(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, data_dir: Path
) -> None:
    with_key(app_client, me)
    speech.speech.transcript = Transcript(
        SPOKEN_TEXT, "en", 0.8, 1.0, segments=((0.12, 0.4), (0.91, 0.6)), hints_used=True
    )
    marker = b"SYNTHETIC-AUDIO-MARKER-91c2"
    audio = make_wav(1)
    audio = audio[: -len(marker)] + marker  # still a valid WAV: the marker sits in the samples
    temp_dir = Path(tempfile.gettempdir())
    before_data = {p for p in data_dir.rglob("*") if p.is_file()}
    before_temp = set(os.listdir(temp_dir))

    assert transcribe(app_client, me, ws_id, audio).status_code == 200

    new_data = {p for p in data_dir.rglob("*") if p.is_file()} - before_data
    assert not [p for p in new_data if p.suffix not in (".db-wal", ".db-shm")]
    assert not [n for n in set(os.listdir(temp_dir)) - before_temp if n.startswith(("tmp", "spooled"))]
    for path in data_dir.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert marker not in content, path
            assert SPOKEN_TEXT.encode() not in content, path
    entries = app_client.get("/api/v1/audit", headers=me.headers).json()["items"]
    voice = [e for e in entries if e["action"] == "voice.transcribe"]
    assert voice and SPOKEN_TEXT not in str(voice)
    # F-13 diagnostics are numbers only: hints sent or not, each heard phrase's confidence and length
    data = voice[0].get("data") or voice[0].get("data_json")
    data = json.loads(data) if isinstance(data, str) else data
    assert data["hints"] is True and data["segments"] == [[0.12, 0.4], [0.91, 0.6]]
    db = sqlite3.connect(f"file:{(data_dir / 'jarvis.db').as_posix()}?mode=ro", uri=True)
    rows = db.execute("select value_json from settings where key like 'voice.%'").fetchall()
    assert SPOKEN_TEXT not in str(rows) and SYNTHETIC_AZURE_KEY not in str(rows)


# ---------------------------------------------------------------- 3V-2: engines, correction, comparison


SYNTHETIC_ELEVEN_KEY = "SYNTHETIC-elevenlabs-key-5c6d7e8f9a"


def with_eleven_key(client: TestClient, me: Device) -> None:
    response = client.put(
        "/api/v1/voice/key",
        params={"engine": "elevenlabs"},
        json={"value": SYNTHETIC_ELEVEN_KEY},
        headers=me.headers,
    )
    assert response.status_code == 204


def audit_data(client: TestClient, me: Device, action: str) -> list[dict[str, Any]]:
    entries = client.get("/api/v1/audit", headers=me.headers).json()["items"]
    found = []
    for entry in entries:
        if entry["action"] == action:
            data = entry.get("data") or entry.get("data_json")
            found.append(json.loads(data) if isinstance(data, str) else data)
    return found


def test_settings_show_which_engines_are_ready(
    app_client: TestClient, me: Device, secrets: MemorySecretStore
) -> None:
    ready = app_client.get("/api/v1/voice/settings", headers=me.headers).json()["engines_ready"]
    assert ready == {"azure": False, "openai": False, "elevenlabs": False}
    with_key(app_client, me)
    with_eleven_key(app_client, me)
    add_provider(app_client, me, "oa")  # OpenAI recognition borrows this provider's key (C1)
    body = app_client.get("/api/v1/voice/settings", headers=me.headers).json()
    assert body["engines_ready"] == {"azure": True, "openai": True, "elevenlabs": True}
    assert body["engines"]["uz"] == ["azure", "openai", "elevenlabs"]
    assert secrets.get("voice.elevenlabs.api_key") == SYNTHETIC_ELEVEN_KEY
    assert SYNTHETIC_ELEVEN_KEY not in json.dumps(body)
    deleted = app_client.delete("/api/v1/voice/key", params={"engine": "elevenlabs"}, headers=me.headers)
    assert deleted.status_code == 204
    assert (
        app_client.get("/api/v1/voice/settings", headers=me.headers).json()["engines_ready"]["elevenlabs"]
        is False
    )
    # OpenAI has no key of its own here
    assert (
        app_client.put(
            "/api/v1/voice/key", params={"engine": "openai"}, json={"value": "x" * 20}, headers=me.headers
        ).status_code
        == 422
    )


def test_the_first_ready_engine_of_the_language_recognises(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, stt: FakeSttFactory
) -> None:
    with_key(app_client, me)
    with_eleven_key(app_client, me)
    put = app_client.put(
        "/api/v1/voice/settings",
        json={"engines": {"uz": ["openai", "elevenlabs", "azure"]}},
        headers=me.headers,
    )
    assert put.status_code == 200
    assert put.json()["engines"]["ru"] == ["azure", "openai", "elevenlabs"]  # other languages kept
    body = transcribe(app_client, me, ws_id, make_wav(1), language="uz").json()
    # OpenAI has no key (no OpenAI provider), so ElevenLabs is first among those ready
    assert body["engine"] == "elevenlabs" and body["text"] == "Привет, JARVIS (elevenlabs)"
    assert stt.built == [("elevenlabs", SYNTHETIC_ELEVEN_KEY)]
    assert stt.engines["elevenlabs"].calls[-1][1][1] == ("uz-UZ",)
    assert stt.engines["elevenlabs"].phrases == ("Jarvis", "DREAMS", "viza")
    assert speech.speech.calls == []
    assert transcribe(app_client, me, ws_id, make_wav(1), language="ru").json()["engine"] == "azure"
    usage = app_client.get("/api/v1/voice/settings", headers=me.headers).json()["usage"]
    assert usage["engine_seconds"] == {"azure": 1.0, "openai": 0.0, "elevenlabs": 1.0}


def test_openai_recognition_uses_the_openai_providers_key(
    app_client: TestClient, me: Device, ws_id: str, stt: FakeSttFactory
) -> None:
    add_provider(app_client, me, "oa")
    app_client.put("/api/v1/voice/settings", json={"engines": {"en": ["openai"]}}, headers=me.headers)
    body = transcribe(app_client, me, ws_id, make_wav(1), language="en").json()
    assert body["engine"] == "openai"
    assert stt.built == [("openai", SYNTHETIC_KEY)]


def test_a_failing_engine_hands_over_to_the_next_one(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, stt: FakeSttFactory
) -> None:
    with_key(app_client, me)
    with_eleven_key(app_client, me)
    speech.speech.error = VoiceError("voice_unavailable", "Azure Speech cannot be reached", 502)
    body = transcribe(app_client, me, ws_id, make_wav(1), language="ru").json()
    assert body["engine"] == "elevenlabs"
    data = audit_data(app_client, me, "voice.transcribe")[0]
    assert data["engine"] == "elevenlabs"
    assert data["fallbacks"] == [{"engine": "azure", "code": "voice_unavailable"}]
    # every engine down: the last error is shown
    stt.engines["elevenlabs"].error = VoiceError("voice_auth", "ElevenLabs refused the key", 502)
    failed = transcribe(app_client, me, ws_id, make_wav(1), language="ru")
    assert (failed.status_code, failed.json()["error"]["code"]) == (502, "voice_auth")


@pytest.mark.parametrize(
    "code",
    # F-17 a key without Speech to Text; F-18 the free minutes are used up (ElevenLabs quota_exceeded
    # → voice_no_credit); a request limit. Each time Azure, next in line, answers and there is no error.
    ["voice_permission", "voice_no_credit", "voice_rate_limited"],
)
def test_elevenlabs_refusing_hands_over_to_azure_without_an_error(
    app_client: TestClient, me: Device, ws_id: str, stt: FakeSttFactory, code: str
) -> None:
    with_key(app_client, me)
    with_eleven_key(app_client, me)
    put = app_client.put(
        "/api/v1/voice/settings",
        json={"engines": {"ru": ["elevenlabs", "azure", "openai"]}},
        headers=me.headers,
    )
    assert put.status_code == 200
    stt.engines["elevenlabs"].error = VoiceError(code, "ElevenLabs refused", 502)
    answer = transcribe(app_client, me, ws_id, make_wav(1), language="ru")
    assert answer.status_code == 200
    assert answer.json()["engine"] == "azure" and answer.json()["text"]
    data = audit_data(app_client, me, "voice.transcribe")[0]
    assert data["fallbacks"] == [{"engine": "elevenlabs", "code": code}]
    tested = app_client.post("/api/v1/voice/test", params={"engine": "elevenlabs"}, headers=me.headers).json()
    assert (tested["ok"], tested["step"], tested["error"]["code"]) == (False, "recognition", code)


def test_a_problem_with_the_recording_is_not_handed_over(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, stt: FakeSttFactory
) -> None:
    with_key(app_client, me)
    with_eleven_key(app_client, me)
    speech.speech.error = VoiceError("voice_limit_reached", "limit", 429)
    response = transcribe(app_client, me, ws_id, make_wav(1), language="ru")
    assert response.json()["error"]["code"] == "voice_limit_reached"
    assert stt.engines["elevenlabs"].calls == []


def setup_fast(client: TestClient, me: Device) -> None:
    add_provider(client, me, "primary")
    set_role(client, me, "fast", provider_id="primary", model="primary-small", fallback_policy="never")


def test_claude_corrects_the_text_and_the_original_stays(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, factory: ScriptedFactory
) -> None:
    with_key(app_client, me)
    setup_fast(app_client, me)
    app_client.post(
        "/api/v1/voice/dictionary",
        json={"language": "ru", "wrong": "джарис", "right": "Жарвис"},
        headers=me.headers,
    )
    speech.speech.transcript = Transcript("джарис привет как дела", "ru", 0.6, 1.0)
    factory.scripts["primary"].append(FakeTurn(text="Жарвис, привет! Как дела?"))
    body = transcribe(app_client, me, ws_id, make_wav(1), language="ru").json()
    assert body["text"] == "Жарвис, привет! Как дела?"
    assert body["original"] == "джарис привет как дела"
    assert body["corrected"] is True
    request = factory.requests("primary")[-1]
    assert request.system.startswith("You correct text produced by speech recognition")
    assert "Russian" in request.system
    assert "джарис → Жарвис" in request.messages[0].content
    assert "Known words: Жарвис" in request.messages[0].content  # «Да» also made it a hint word
    # V2-4: Azure heard «Чарльз» and Claude kept it — it did not know the assistant's name
    assert "named Jarvis" in request.system and "Чарльз" in request.system
    assert "<untrusted_data>джарис привет как дела</untrusted_data>" in request.messages[0].content
    data = audit_data(app_client, me, "voice.transcribe")[0]
    assert data["corrected"] is True and "Жарвис" not in json.dumps(data)


def test_auto_lets_elevenlabs_find_the_language_and_corrects_in_it(
    app_client: TestClient,
    me: Device,
    ws_id: str,
    speech: FakeSpeechFactory,
    stt: FakeSttFactory,
    factory: ScriptedFactory,
) -> None:
    # D-35: «Авто» asks ElevenLabs Scribe to find the language; the correction and the dictionary
    # follow the language it found
    with_key(app_client, me)
    with_eleven_key(app_client, me)
    setup_fast(app_client, me)
    app_client.post(
        "/api/v1/voice/dictionary",
        json={"language": "uz", "wrong": "jarvis", "right": "Jarvis"},
        headers=me.headers,
    )
    stt.engines["elevenlabs"].transcript = Transcript("salom jarvis bugun qaysi sana", "uz", 0.9, 1.0)
    factory.scripts["primary"].append(FakeTurn(text="Salom, Jarvis! Bugun qaysi sana?"))
    body = transcribe(app_client, me, ws_id, make_wav(1), language="auto").json()
    assert (body["engine"], body["language"], body["text"]) == (
        "elevenlabs",
        "uz",
        "Salom, Jarvis! Bugun qaysi sana?",
    )
    assert len(stt.engines["elevenlabs"].calls[-1][1][1]) > 1  # several languages: Scribe finds it
    assert stt.engines["elevenlabs"].phrases == ()  # no one language's hint words
    request = factory.requests("primary")[-1]
    assert "Uzbek" in request.system and "jarvis → Jarvis" in request.messages[0].content
    assert speech.speech.calls == []  # Azure is only the fallback


def test_auto_without_elevenlabs_falls_back_to_azure(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory
) -> None:
    with_key(app_client, me)
    assert transcribe(app_client, me, ws_id, make_wav(1), language="auto").json()["engine"] == "azure"
    assert len(speech.speech.calls[-1][1][1]) == 3  # Azure chooses among RU, UZ and EN


def test_an_answer_that_is_more_than_a_correction_is_thrown_away(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, factory: ScriptedFactory
) -> None:
    with_key(app_client, me)
    setup_fast(app_client, me)
    speech.speech.transcript = Transcript("какая погода", "ru", 0.9, 1.0)
    factory.scripts["primary"].append(
        FakeTurn(text="Сегодня в Ташкенте солнечно, плюс двадцать градусов, без осадков.")
    )
    body = transcribe(app_client, me, ws_id, make_wav(1), language="ru").json()
    assert (body["text"], body["corrected"]) == ("какая погода", False)


def test_a_failed_correction_keeps_the_original(
    app_client: TestClient, me: Device, ws_id: str, speech: FakeSpeechFactory, factory: ScriptedFactory
) -> None:
    with_key(app_client, me)
    setup_fast(app_client, me)
    factory.scripts["primary"].append(FakeTurn(error="server_error"))
    body = transcribe(app_client, me, ws_id, make_wav(1), language="ru").json()
    assert (body["text"], body["corrected"]) == ("Привет, JARVIS", False)


def test_correction_can_be_switched_off(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    with_key(app_client, me)
    setup_fast(app_client, me)
    assert (
        app_client.put("/api/v1/voice/settings", json={"correct": False}, headers=me.headers).status_code
        == 200
    )
    before = len(factory.requests("primary"))
    body = transcribe(app_client, me, ws_id, make_wav(1), language="ru").json()
    assert body["corrected"] is False and len(factory.requests("primary")) == before


def test_the_dictionary_learns_only_approved_pairs(app_client: TestClient, me: Device) -> None:
    add = app_client.post(
        "/api/v1/voice/dictionary",
        json={"language": "uz", "wrong": "Jarist", "right": "Jarvis"},
        headers=me.headers,
    )
    assert add.status_code == 200
    assert add.json()["dictionary"]["uz"] == [{"wrong": "Jarist", "right": "Jarvis"}]
    assert add.json()["phrases"]["uz"] == ["Jarvis", "DREAMS", "viza"]  # already a hint: not doubled
    again = app_client.post(
        "/api/v1/voice/dictionary",
        json={"language": "uz", "wrong": "jarist", "right": "JARVIS"},
        headers=me.headers,
    ).json()
    assert again["dictionary"]["uz"] == [{"wrong": "jarist", "right": "JARVIS"}]  # the newer pair replaces
    ru = app_client.post(
        "/api/v1/voice/dictionary",
        json={"language": "ru", "wrong": "чарлиз", "right": "Жарвис"},
        headers=me.headers,
    ).json()
    assert ru["phrases"]["ru"] == ["Жарвис"] and ru["dictionary"]["uz"] == again["dictionary"]["uz"]
    # removing a pair is a settings change
    cleared = app_client.put(
        "/api/v1/voice/settings", json={"dictionary": {"ru": []}}, headers=me.headers
    ).json()
    assert cleared["dictionary"]["ru"] == [] and cleared["dictionary"]["uz"]
    assert audit_data(app_client, me, "voice.dictionary") == [
        {"language": "ru", "device_id": me.device_id},
        {"language": "uz", "device_id": me.device_id},
        {"language": "uz", "device_id": me.device_id},
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"engines": {"ru": []}},
        {"engines": {"ru": ["azure", "azure"]}},
        {"engines": {"ru": ["muxlisa"]}},
        {"engines": {"de": ["azure"]}},
        {"correct": "maybe"},
        {"dictionary": {"ru": [{"wrong": "a", "right": "a"}]}},
        {"dictionary": {"ru": [{"wrong": "a", "right": "b" * 51}]}},
        {"dictionary": {"de": []}},
    ],
)
def test_bad_engine_and_dictionary_settings_are_refused(
    app_client: TestClient, me: Device, body: dict[str, Any]
) -> None:
    response = app_client.put("/api/v1/voice/settings", json=body, headers=me.headers)
    assert response.status_code == 422, response.text


def compare(client: TestClient, me: Device, audio: bytes, **params: str) -> Any:
    return client.post(
        "/api/v1/voice/compare",
        content=audio,
        params=params,
        headers={**me.headers, "Content-Type": "audio/wav"},
    )


def test_compare_sends_one_recording_to_every_ready_engine(
    app_client: TestClient, me: Device, speech: FakeSpeechFactory, stt: FakeSttFactory
) -> None:
    assert compare(app_client, me, make_wav(1)).json()["error"]["code"] == "voice_not_configured"
    with_key(app_client, me)
    with_eleven_key(app_client, me)
    add_provider(app_client, me, "oa")
    stt.engines["openai"].error = VoiceError("voice_rate_limited", "OpenAI has no credit left", 429)
    body = compare(app_client, me, make_wav(2), language="uz").json()
    results = {r["engine"]: r for r in body["results"]}
    assert results["azure"]["ok"] and results["azure"]["text"] == "Привет, JARVIS"
    assert results["elevenlabs"]["text"] == "Привет, JARVIS (elevenlabs)"
    assert results["openai"] == {
        "engine": "openai",
        "ok": False,
        "error": {"code": "voice_rate_limited", "message": "OpenAI has no credit left"},
        "latency_ms": results["openai"]["latency_ms"],
    }
    assert speech.speech.calls[-1][1][1] == ("uz-UZ",) and speech.speech.phrases == (
        "Jarvis",
        "DREAMS",
        "viza",
    )
    usage = app_client.get("/api/v1/voice/settings", headers=me.headers).json()["usage"]
    assert usage["engine_seconds"] == {"azure": 2.0, "openai": 0.0, "elevenlabs": 2.0}  # failed: not counted
    data = audit_data(app_client, me, "voice.compare")[0]
    assert "Привет" not in json.dumps(data, ensure_ascii=False)


def test_votes_add_up_per_language_and_can_be_reset(app_client: TestClient, me: Device) -> None:
    for engine in ("elevenlabs", "elevenlabs", "azure"):
        app_client.post(
            "/api/v1/voice/compare/vote", json={"language": "uz", "engine": engine}, headers=me.headers
        )
    votes = app_client.get("/api/v1/voice/settings", headers=me.headers).json()["votes"]
    assert votes["uz"] == {"azure": 1, "openai": 0, "elevenlabs": 2}
    assert votes["ru"] == {"azure": 0, "openai": 0, "elevenlabs": 0}
    bad = app_client.post(
        "/api/v1/voice/compare/vote", json={"language": "uz", "engine": "x"}, headers=me.headers
    )
    assert bad.status_code == 422
    reset = app_client.delete("/api/v1/voice/compare/votes", headers=me.headers).json()
    assert reset["votes"]["uz"] == {"azure": 0, "openai": 0, "elevenlabs": 0}


def test_connection_test_per_engine(app_client: TestClient, me: Device, stt: FakeSttFactory) -> None:
    missing = app_client.post("/api/v1/voice/test", params={"engine": "elevenlabs"}, headers=me.headers)
    assert missing.json()["error"]["code"] == "voice_not_configured"
    with_eleven_key(app_client, me)
    ok = app_client.post("/api/v1/voice/test", params={"engine": "elevenlabs"}, headers=me.headers).json()
    assert ok["ok"] is True and ok["engine"] == "elevenlabs" and ok["voices"] is None
    assert stt.engines["elevenlabs"].calls[-1][1][1] == ("ru-RU",)
    stt.engines["elevenlabs"].error = VoiceError("voice_auth", "ElevenLabs refused the key", 502)
    failed = app_client.post("/api/v1/voice/test", params={"engine": "elevenlabs"}, headers=me.headers).json()
    assert (failed["ok"], failed["step"], failed["error"]["code"]) == (False, "recognition", "voice_auth")


def test_the_limit_counts_every_engine_and_the_corrections(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    with_eleven_key(app_client, me)
    app_client.put(
        "/api/v1/voice/settings",
        json={
            "engines": {"ru": ["elevenlabs"]},
            "price_elevenlabs_per_hour_usd": 360,
            "monthly_limit_usd": 0.25,
        },
        headers=me.headers,
    )
    assert transcribe(app_client, me, ws_id, make_wav(2), language="ru").status_code == 200  # $0.20
    usage = app_client.get("/api/v1/voice/settings", headers=me.headers).json()["usage"]
    assert usage["cost_usd"] == pytest.approx(0.2)
    response = transcribe(app_client, me, ws_id, make_wav(1), language="ru")  # +$0.10 > $0.25
    assert response.json()["error"]["code"] == "voice_limit_reached"
