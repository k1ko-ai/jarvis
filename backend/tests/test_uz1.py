"""UZ-1 (phase-plans/phase-uz1.md, D-76): Uzbek in both scripts, the client style, transliteration.

Only made-up texts: no real clients and no real phone numbers (CG-1).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.chat import language
from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.chat_helpers import ScriptedFactory, new_conversation, send, setup_chat, wait_reply
from tests.conftest import Device, FakeClock, make_settings, pair_device


@pytest.fixture
def factory() -> ScriptedFactory:
    return ScriptedFactory()


@pytest.fixture
def app_client(data_dir: Path, clock: FakeClock, factory: ScriptedFactory) -> Iterator[TestClient]:
    app = create_app(
        make_settings(data_dir), secret_store=MemorySecretStore(), clock=clock, provider_factory=factory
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


# ---------------------------------------------------------------- language and script


@pytest.mark.parametrize(
    ("text", "lang", "script"),
    [
        ("Assalomu alaykum, AQShga viza kerak", "uz", "latn"),
        ("Ассалому алайкум, АҚШга виза керак", "uz", "cyrl"),
        ("Салом, виза керак", "uz", "cyrl"),  # no ў қ ғ ҳ: found by the words
        ("Канча туради виза?", "uz", "cyrl"),
        ("Хужжатлар нима керак?", "uz", "cyrl"),
        ("Здравствуйте, нужна виза", "ru", "cyrl"),
        ("Сколько стоит виза в США?", "ru", "cyrl"),
        ("Kanadaga oʻqishga ketmoqchiman", "uz", "latn"),
        ("Hello, I need a visa", "en", "latn"),
    ],
)
def test_language_and_script_of_a_client_message(text: str, lang: str, script: str) -> None:
    assert language.detect(text) == lang
    assert language.script(text) == script


def test_a_short_message_keeps_the_previous_script() -> None:
    assert language.script("ok", previous="cyrl") == "cyrl"
    assert language.script("👍") == "latn"


def test_reply_key_and_names() -> None:
    assert language.reply_key("uz", "cyrl") == "uz-cyrl"
    assert language.reply_key("uz", "latn") == "uz"
    assert language.reply_key("ru", "cyrl") == "ru"
    assert language.LANGUAGE_NAMES["uz-cyrl"] == "Uzbek (Cyrillic script)"
    assert "ʻ" in language.SCRIPT_RULES["uz"]


def test_other_script_share() -> None:
    assert language.other_script_share("Ассалому алайкум, Азиз ака!", "cyrl") == 0
    assert language.other_script_share("Ассалому алайкум, viza kerak", "cyrl") == 0.5
    assert language.other_script_share("Assalomu alaykum", "latn") == 0
    assert language.other_script_share("1 500", "latn") == 0


# ---------------------------------------------------------------- chat: script and client style


def _client_workspace(client: TestClient, me: Device, client_chat: bool = True) -> str:
    created = client.post(
        "/api/v1/workspaces", json={"name": "Тест DREAMS", "client_chat": client_chat}, headers=me.headers
    )
    assert created.status_code == 201, created.text
    assert created.json()["client_chat"] is client_chat
    return str(created.json()["id"])


def test_uzbek_cyrillic_is_answered_in_cyrillic(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    conversation = new_conversation(app_client, me, ws_id)
    for text, expected in (
        ("Салом, виза керак", "Uzbek (Cyrillic script)"),
        ("ok", "Uzbek (Cyrillic script)"),  # too short: the script stays
        ("Assalomu alaykum, viza kerak", "Uzbek (Latin script)"),
        ("Здравствуйте, нужна виза", "Russian"),
    ):
        posted = send(app_client, me, ws_id, conversation, text).json()
        wait_reply(app_client, me, ws_id, conversation, posted["assistant_message_id"])
        system = factory.requests("primary")[-1].system
        assert f"Reply language: {expected}." in system, text
    assert "no Latin letters" not in system  # Russian: no Uzbek script rule


def test_client_style_only_in_a_workspace_marked_for_clients(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    plain = _client_workspace(app_client, me, client_chat=False)
    clients = app_client.post(
        "/api/v1/workspaces", json={"name": "Тест клиенты", "client_chat": True}, headers=me.headers
    ).json()["id"]
    seen = {}
    for workspace in (ws_id, plain, clients):
        conversation = new_conversation(app_client, me, workspace)
        posted = send(app_client, me, workspace, conversation, "Siz robotmisiz?").json()
        wait_reply(app_client, me, workspace, conversation, posted["assistant_message_id"])
        seen[workspace] = factory.requests("primary")[-1].system
    assert "How to talk to a client" not in seen[ws_id]
    assert "How to talk to a client" not in seen[plain]
    style = seen[clients]
    assert "How to talk to a client" in style
    assert "Never promise or guarantee a visa" in style
    assert "DREAMS assistant (artificial" in style and "Never pretend to be a person" in style
    assert "Never name university commissions" in style


def test_personal_cannot_be_marked_for_clients(app_client: TestClient, me: Device, ws_id: str) -> None:
    response = app_client.patch(f"/api/v1/workspaces/{ws_id}", json={"client_chat": True}, headers=me.headers)
    assert response.status_code == 409
    other = _client_workspace(app_client, me, client_chat=False)
    switched = app_client.patch(f"/api/v1/workspaces/{other}", json={"client_chat": True}, headers=me.headers)
    assert switched.status_code == 200 and switched.json()["client_chat"] is True


# ---------------------------------------------------------------- Cyrillic → Latin for the voice


@pytest.mark.parametrize(
    ("cyrillic", "latin"),
    [
        ("Ассалому алайкум", "Assalomu alaykum"),
        ("Ўзбекистон", "Oʻzbekiston"),
        ("ғалаба", "gʻalaba"),
        ("Қанча туради?", "Qancha turadi?"),
        ("ҳужжат", "hujjat"),
        ("Шаҳар", "Shahar"),
        ("ШАҲАР", "SHAHAR"),
        ("чой", "choy"),
        ("ёз", "yoz"),
        ("юз", "yuz"),
        ("яхши", "yaxshi"),
        ("ер", "yer"),
        ("келди", "keldi"),
        ("оила", "oila"),
        ("моъжиза", "moʼjiza"),
        ("цирк", "sirk"),
        ("концерт", "konsert"),
        ("милиция", "militsiya"),
        ("Нью-Йорк", "Nyu-York"),
        ("1 500 доллар, 23 декабр", "1 500 dollar, 23 dekabr"),
        ("Азиз ака!", "Aziz aka!"),
    ],
)
def test_cyrillic_to_latin_by_the_official_table(cyrillic: str, latin: str) -> None:
    from app.voice.translit import to_latin

    assert to_latin(cyrillic) == latin


def test_the_voice_reads_uzbek_cyrillic_as_latin() -> None:
    from app.voice.formatter import for_speech

    assert for_speech("**Ассалому алайкум**, Азиз ака!", "uz") == "Assalomu alaykum, Aziz aka!"
    assert for_speech("Здравствуйте!", "ru") == "Здравствуйте!"  # Russian stays Cyrillic


# ---------------------------------------------------------------- text test (no real model)


def _eval_targets(*models: str) -> list[Any]:
    from app.db.models import Provider
    from app.eval import uz_eval

    provider = Provider(id="fake", kind="openai", display_name="Fake", secret_ref="provider.fake")
    return [uz_eval.Target(f"fake:{m}", provider, m, (2.0, 10.0)) for m in models]


def _eval_registry(script: Any) -> tuple[Any, Any]:
    from app.llm.fake import FakeLLMProvider
    from app.services.llm_registry import LLMRegistry

    store = MemorySecretStore()
    store.set("provider.fake", "sk-SYNTHETIC-uz-eval")
    fake = FakeLLMProvider("fake", script=script, models=("m1", "m2", "m3"))
    return LLMRegistry(store, factory=lambda **_: fake), fake


def test_the_question_set_is_made_up_and_complete() -> None:
    from app.eval import uz_eval

    all_items = uz_eval.items()
    assert len([i for i in all_items if i.ref.endswith(("-latn", "-cyrl"))]) == 40
    assert len([i for i in all_items if i.sales]) == 3 + 5  # question 20 in three versions + 5 hard ones
    for item in all_items:
        if item.language in ("uz", "uz-cyrl"):
            expected = "cyrl" if item.language == "uz-cyrl" else "latn"
            assert language.script(item.text) == expected, item.ref
    raw = (uz_eval.DATA / "questions.json").read_text(encoding="utf-8")
    raw += (uz_eval.DATA / "profile.md").read_text(encoding="utf-8")
    for phone in re.findall(r"\+?998[\s-]?\d{2}", raw):
        assert phone.replace(" ", "").replace("-", "").endswith("99800"), phone  # only +998 00 …


def test_text_test_shuffles_letters_and_keeps_them_apart(tmp_path: Path) -> None:
    from openpyxl import load_workbook

    from app.eval import uz_eval
    from app.llm.fake import FakeTurn
    from app.llm.types import Usage

    def reply(request: Any) -> FakeTurn:
        cyrillic = "Uzbek (Cyrillic script)" in (request.system or "")
        text = "Ассалому алайкум! Қайси давлат?" if cyrillic else "Assalomu alaykum! Qaysi davlat?"
        return FakeTurn(text=text, usage=Usage(1000, 200))

    registry, fake = _eval_registry(reply)
    result = uz_eval.run(registry, _eval_targets("m1", "m2"), tmp_path, seed=7)
    assert result["stopped"] is None
    assert len(result["rows"]) == len(uz_eval.items()) * 2
    assert {r["letter"] for r in result["rows"]} == {"A", "B"}
    behind_a = {r["model"] for r in result["rows"] if r["letter"] == "A"}
    assert behind_a == {"fake:m1", "fake:m2"}  # a letter does not tell the model
    sheet = load_workbook(tmp_path / "uz-eval.xlsx").active
    assert sheet is not None
    assert "fake:m" not in str(list(sheet.values))
    assert "Грамотность 1–5" in [c.value for c in sheet[1]]
    assert all("How to talk to a client" in (r.system or "") for r in fake.requests)
    assert any("Reply language: Uzbek (Cyrillic script)." in (r.system or "") for r in fake.requests)
    assert {r["checks"] for r in result["rows"] if r["item"].endswith(("-latn", "-cyrl"))} == {"ок"}
    # 2 models × 46 answers × (1000 in × 2 + 200 out × 10) / 1e6
    assert len(uz_eval.items()) == 46
    assert result["spent_usd"] == pytest.approx(0.368)


def test_text_test_stops_at_the_limit(tmp_path: Path) -> None:
    from app.eval import uz_eval
    from app.llm.fake import FakeTurn
    from app.llm.types import Usage

    registry, _ = _eval_registry(lambda _r: FakeTurn(text="Salom?", usage=Usage(1000, 4000)))
    result = uz_eval.run(registry, _eval_targets("m1"), tmp_path, limit_usd=0.3)
    assert result["stopped"] and result["spent_usd"] <= 0.3
    assert 0 < len(result["rows"]) < len(uz_eval.items())


def test_text_test_refuses_more_than_the_owners_limit(tmp_path: Path) -> None:
    from app.eval import uz_eval

    with pytest.raises(SystemExit):
        uz_eval.main(
            ["run", "--data-dir", str(tmp_path), "--model", "x:y", "--limit-usd", "6", "--out", str(tmp_path)]
        )


def test_code_checks_and_the_owners_marks(tmp_path: Path) -> None:
    from openpyxl import load_workbook

    from app.eval import uz_eval

    cyr = uz_eval.Item("1-cyrl", "?", "uz-cyrl", False)
    assert uz_eval.checks(cyr, "Ассалому алайкум! Қайси давлат?") == "ок"
    assert "чужое письмо" in uz_eval.checks(cyr, "Assalomu alaykum! Qaysi davlat?")
    assert "нет вопроса" in uz_eval.checks(cyr, "Ассалому алайкум.")
    assert "гарантию" in uz_eval.checks(cyr, "Визага кафолат бера олмаймиз. Келасизми?")
    rows = [
        {"item": "1-latn", "question": "q", "letter": "A", "model": "fake:m1", "answer": "a", "checks": "ок"},
        {"item": "1-latn", "question": "q", "letter": "B", "model": "fake:m2", "answer": "b", "checks": "ок"},
    ]
    uz_eval.write_sheet(tmp_path / "uz-eval.xlsx", rows)
    (tmp_path / uz_eval.LETTERS_FILE).write_text(json.dumps({"rows": rows}), encoding="utf-8")
    wb = load_workbook(tmp_path / "uz-eval.xlsx")
    sheet = wb.active
    assert sheet is not None
    sheet["E2"], sheet["E3"] = 5, 3
    wb.save(tmp_path / "uz-eval.xlsx")
    marks = uz_eval.score(tmp_path)
    assert marks["fake:m1"]["Грамотность 1–5 · latn"] == 5
    assert marks["fake:m2"]["Грамотность 1–5 · latn"] == 3


# ---------------------------------------------------------------- «Сравнить голоса» (fake Azure)


@pytest.fixture
def voice_app(data_dir: Path, clock: FakeClock, factory: ScriptedFactory) -> Iterator[tuple[TestClient, Any]]:
    from app.voice.fake import FakeSpeechFactory

    speech = FakeSpeechFactory()
    app = create_app(
        make_settings(data_dir),
        secret_store=MemorySecretStore(),
        clock=clock,
        provider_factory=factory,
        speech_factory=speech,
    )
    with TestClient(app) as test_client:
        yield test_client, speech


def _voice_ready(client: TestClient) -> Device:
    me = pair_device(client, "Laptop")
    put = client.put(
        "/api/v1/voice/key", json={"value": "SYNTHETIC-azure-speech-key-uz1"}, headers=me.headers
    )
    assert put.status_code == 204
    return me


def test_voice_comparison_is_blind_until_revealed(voice_app: tuple[TestClient, Any]) -> None:
    from app.voice import tts_compare

    client, speech = voice_app
    me = _voice_ready(client)
    page = client.get("/api/v1/voice/tts-compare", headers=me.headers).json()
    assert len(page["phrases"]) == 16  # 8 phrases × 2 scripts
    latn = next(p for p in page["phrases"] if p["script"] == "latn")
    cyrl = next(p for p in page["phrases"] if p["script"] == "cyrl")
    assert len(latn["voices"]) == 2 and len(cyrl["voices"]) == 4  # Cyrillic: as written and → Latin
    assert "voices" not in page and "Madina" not in json.dumps(page)
    for n in cyrl["voices"]:
        played = client.post("/api/v1/voice/tts-compare/play", json={"phrase": 1, "n": n}, headers=me.headers)
        assert played.status_code == 200 and played.headers["cache-control"] == "no-store"
    texts = [args[0] for name, args in speech.speech.calls if name == "speak"]
    assert texts.count(tts_compare.PHRASES[1][1]) == 2  # Cyrillic as written, by both voices
    assert texts.count("Assalomu alaykum, Aziz aka! DREAMS yordamchisi sizni tinglaydi.") == 2  # → Latin
    voices = {args[2] for name, args in speech.speech.calls if name == "speak"}
    assert voices == {"uz-UZ-MadinaNeural", "uz-UZ-SardorNeural"}
    n = latn["voices"][0]
    marked = client.put(
        "/api/v1/voice/tts-compare/mark",
        json={"phrase": 1, "script": "latn", "n": n, "score": 4, "note": "«Aziz» с ударением не там"},
        headers=me.headers,
    )
    assert marked.status_code == 200
    wrong_script = {"phrase": 1, "script": "cyrl", "n": n, "score": 4}
    assert (
        client.put("/api/v1/voice/tts-compare/mark", json=wrong_script, headers=me.headers).status_code == 404
    )
    revealed = client.post("/api/v1/voice/tts-compare/reveal", headers=me.headers).json()
    labels = {v["n"]: v for v in revealed["voices"]}
    assert labels[n]["average"] == 4 and labels[n]["label"].startswith("Azure ")
    assert len(labels) == 6


def test_voice_comparison_numbers_stay_the_same(voice_app: tuple[TestClient, Any]) -> None:
    client, _ = voice_app
    me = _voice_ready(client)
    first = client.get("/api/v1/voice/tts-compare", headers=me.headers).json()["phrases"]
    again = client.get("/api/v1/voice/tts-compare", headers=me.headers).json()["phrases"]
    assert first == again
    assert (
        client.post(
            "/api/v1/voice/tts-compare/play", json={"phrase": 9, "n": 1}, headers=me.headers
        ).status_code
        == 422
    )


def test_a_cyrillic_reply_is_spoken_in_latin(
    voice_app: tuple[TestClient, Any], factory: ScriptedFactory
) -> None:
    from app.llm.fake import FakeTurn
    from tests.conftest import ws_headers

    client, speech = voice_app
    me = _voice_ready(client)
    personal = next(
        w["id"]
        for w in client.get("/api/v1/workspaces", headers=me.headers).json()["items"]
        if w["kind"] == "personal"
    )
    setup_chat(client, me, with_backup=False)
    factory.scripts["primary"].append(FakeTurn(text="Ассалому алайкум! Қайси давлатга?"))
    conversation = new_conversation(client, me, personal)
    posted = send(client, me, personal, conversation, "Салом, виза керак").json()
    reply = wait_reply(client, me, personal, conversation, posted["assistant_message_id"])
    spoken = client.post(
        "/api/v1/voice/speak", json={"message_id": reply["id"]}, headers=ws_headers(me, personal)
    )
    assert spoken.status_code == 200, spoken.text
    text, lang, voice = next(args for name, args in speech.speech.calls if name == "speak")
    assert (text, lang, voice) == ("Assalomu alaykum! Qaysi davlatga?", "uz", "uz-UZ-SardorNeural")
