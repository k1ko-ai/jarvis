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

from app.chat import client_reply, language
from app.llm.fake import FakeTurn
from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.chat_helpers import ScriptedFactory, new_conversation, send, set_role, setup_chat, wait_reply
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
        ("Kanadaga viza necha pul?", "uz", "latn"),  # D-84: the owner's price question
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
    assert "Never promise a visa" in style
    assert "Do not bring up the embassy, a refusal or a guarantee yourself" in style
    assert "two concrete consultation times" in style
    assert "never speak for an embassy: the embassy decides" not in style  # the old unconditional rule
    assert "first what DREAMS guarantees" in style
    assert "DREAMS assistant (artificial" in style and "Never pretend to be a person" in style
    assert "Never name university commissions" in style
    assert "Never name a price, sum, currency, discount or payment terms" in style  # D-84
    assert "Prices only from the DREAMS profile price list" not in style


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


# -------------------------------------------------------- part 2: the role client, the reply check (D-82)

BAD = (
    "Визани ваъда қила олмаймиз, қарорни элчихона чиқаради. "
    "Биз ҳужжатлар ва анкетани тайёрлаймиз. Сафардан мақсадингиз нима?"
)
GOOD = (
    "Биз ҳужжатлар ва анкетани тайёрлаймиз, суҳбатга ҳам тайёрлаймиз. Сафардан мақсадингиз нима? "
    "Эртага 11:00 ёки 15:00 да маслаҳатга келасизми?"
)
QUESTION = "Канадага виза олса бўладими?"


def _client_chat(app_client: TestClient, me: Device, text: str) -> tuple[str, dict[str, Any]]:
    setup_chat(app_client, me, with_backup=False)
    workspace = _client_workspace(app_client, me)
    conversation = new_conversation(app_client, me, workspace)
    posted = send(app_client, me, workspace, conversation, text).json()
    return workspace, wait_reply(app_client, me, workspace, conversation, posted["assistant_message_id"])


def test_the_owners_question_gets_no_embassy_and_no_promise(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    factory.scripts["primary"] = [FakeTurn(text=BAD), FakeTurn(text=GOOD)]
    _, reply = _client_chat(app_client, me, QUESTION)
    assert reply["status"] == "done"
    assert "элчихона" not in reply["content"].lower() and "ваъда" not in reply["content"].lower()
    assert reply["content"] == GOOD
    second = factory.requests("primary")[-1].system
    assert "Your previous draft was rejected" in second and "did not ask about them" in second
    assert len(factory.requests("primary")) == 2


def test_a_second_such_reply_loses_its_embassy_sentences(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    factory.scripts["primary"] = [FakeTurn(text=BAD), FakeTurn(text=BAD)]
    _, reply = _client_chat(app_client, me, QUESTION)
    text = reply["content"].lower()
    assert "элчихона" not in text and "ваъда" not in text
    assert reply["content"] == "Биз ҳужжатлар ва анкетани тайёрлаймиз. Сафардан мақсадингиз нима?"


def test_asked_about_a_guarantee_the_embassy_may_be_named(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    honest = "Биз ҳужжатлар тўғри ва ўз вақтида тайёр бўлишини кафолатлаймиз. Қарорни элчихона қабул қилади."
    factory.scripts["primary"] = [FakeTurn(text=honest)]
    _, reply = _client_chat(app_client, me, "Визага кафолат берасизларми?")
    assert reply["content"] == honest
    assert len(factory.requests("primary")) == 1


def test_a_reply_in_the_other_script_is_written_again(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    latin = "Biz hujjatlar va anketani tayyorlaymiz. Safardan maqsadingiz nima? Ertaga 11:00 yoki 15:00?"
    factory.scripts["primary"] = [FakeTurn(text=latin), FakeTurn(text=GOOD)]
    _, reply = _client_chat(app_client, me, QUESTION)
    assert reply["content"] == GOOD
    assert "client's script" in factory.requests("primary")[-1].system


def test_clients_are_answered_by_the_role_client_and_personal_by_main(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    set_role(app_client, me, "client", provider_id="primary", model="primary-large", fallback_policy="never")
    workspace = _client_workspace(app_client, me)
    for space, model, role in ((workspace, "primary-large", "client"), (ws_id, "primary-small", "main")):
        conversation = new_conversation(app_client, me, space)
        posted = send(app_client, me, space, conversation, QUESTION).json()
        reply = wait_reply(app_client, me, space, conversation, posted["assistant_message_id"])
        assert factory.requests("primary")[-1].model == model
        assert reply["used"]["role"] == role


def test_without_a_client_model_clients_are_not_answered_by_main(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    set_role(app_client, me, "client", provider_id=None, model=None)
    workspace = _client_workspace(app_client, me)
    conversation = new_conversation(app_client, me, workspace)
    response = send(app_client, me, workspace, conversation, QUESTION)
    assert response.status_code == 409 and response.json()["error"]["code"] == "provider_not_configured"
    assert "'client'" in response.json()["error"]["message"]
    assert factory.requests("primary") == []


@pytest.mark.parametrize(
    ("reply", "client", "found"),
    [
        (BAD, QUESTION, ["embassy"]),
        ("Afsuski, viza kafolatini bera olmaymiz.", "Kanadaga viza olsa boʻladimi?", ["embassy"]),
        ("Мы не можем обещать визу: решает посольство.", "Можно получить визу в Канаду?", ["embassy"]),
        (GOOD, QUESTION, []),
        ("Qarorni elchixona qabul qiladi.", "Kafolat berasizlarmi?", []),
        ("Qarorni elchixona qabul qiladi.", "Oldin rad etishgan edi", []),
        ("Biz hujjatlarni tayyorlaymiz. Maqsadingiz nima?", QUESTION, ["script"]),
    ],
)
def test_what_the_reply_check_finds(reply: str, client: str, found: list[str]) -> None:
    lang, script = language.detect(client), language.script(client)
    assert client_reply.problems(reply, client, lang, script) == found


def test_the_migration_gives_the_role_client_opus(tmp_path: Path) -> None:
    import sqlite3

    from app.db.engine import downgrade_database, upgrade_database

    db = tmp_path / "jarvis.db"
    upgrade_database(db, "0009_uz1")
    with sqlite3.connect(db) as connection:
        connection.execute(
            "INSERT INTO providers (id, kind, display_name, secret_ref, enabled, is_default, created_at, "
            "updated_at) VALUES ('claude', 'anthropic', 'Claude', 'provider.claude', 1, 0, 'now', 'now')"
        )
    upgrade_database(db)
    with sqlite3.connect(db) as connection:
        row = connection.execute(
            "SELECT provider_id, model, fallback_provider_id, fallback_policy FROM model_roles "
            "WHERE role = 'client'"
        ).fetchone()
        assert row == ("claude", "claude-opus-5-5", None, "never")
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert (
            "REFERENCES model_roles(role)"
            in connection.execute("SELECT sql FROM sqlite_master WHERE name = 'agent_profiles'").fetchone()[0]
        )
    downgrade_database(db, "0009_uz1")
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT count(*) FROM model_roles WHERE role = 'client'").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM model_roles").fetchone() == (10,)


# -------------------------------------------------------- a later reply: no greeting, no repeats (D-83)

FIRST = (
    "Ассалому алайкум! Биз ҳужжатлар ва анкетани тайёрлаймиз. Сафардан мақсадингиз нима? "
    "Эртага 11:00 ёки 16:00 да маслаҳатга келасизми?"
)
ROBOT = (
    "Ассалому алайкум! Исмингиз нима? Сафардан мақсадингиз нима? "
    "Эртага 11:00 ёки 16:00 да маслаҳатга келасизми?"
)
LATER = (
    "Канадада ўқиш учун ҳам ёрдам берамиз: университет танлаймиз ва ҳужжатларни тайёрлаймиз. "
    "Қачон келсангиз бўлади?"
)
NEXT = "Ўқиш учун Канадага бормоқчиман, нархи қанча?"


def _two_messages(app_client: TestClient, me: Device) -> tuple[dict[str, Any], dict[str, Any]]:
    setup_chat(app_client, me, with_backup=False)
    workspace = _client_workspace(app_client, me)
    conversation = new_conversation(app_client, me, workspace)
    replies = []
    for text in (QUESTION, NEXT):
        posted = send(app_client, me, workspace, conversation, text).json()
        replies.append(wait_reply(app_client, me, workspace, conversation, posted["assistant_message_id"]))
    return replies[0], replies[1]


def test_the_second_reply_neither_greets_nor_repeats_the_time(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    factory.scripts["primary"] = [FakeTurn(text=FIRST), FakeTurn(text=ROBOT), FakeTurn(text=LATER)]
    first, second = _two_messages(app_client, me)
    assert first["content"] == FIRST
    assert second["content"] == LATER
    assert "ассалому" not in second["content"].lower() and "11:00 ёки 16:00" not in second["content"]
    requests = factory.requests("primary")
    assert "This is the first reply in this conversation" in requests[0].system
    assert "This is not the first reply" in requests[1].system
    assert "Do not greet" in requests[2].system and "Do not repeat" in requests[2].system
    assert second["used"]["client_check"]["rejected"] == ["greeting", "repeat"]


def test_a_second_robot_reply_loses_the_greeting_and_the_repeats(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    factory.scripts["primary"] = [FakeTurn(text=FIRST), FakeTurn(text=ROBOT), FakeTurn(text=ROBOT)]
    _, second = _two_messages(app_client, me)
    assert second["content"] == "Исмингиз нима?"
    assert second["used"]["client_check"]["trimmed"] is True


@pytest.mark.parametrize(
    ("reply", "found"),
    [
        (ROBOT, ["greeting", "repeat"]),
        ("Ассалому алайкум! Канадада ўқиш ҳам бор.", ["greeting", "repeat"]),
        ("Салом. Канадада ўқиш ҳам бор.", ["greeting"]),
        ("Сафардан мақсадингиз нима?", ["repeat"]),  # the same question word for word
        ("Индинга 11:00 ёки 16:00 қулайми?", ["repeat"]),  # the same times again
        ("Индинга 10:00 ёки 15:00 қулайми?", []),  # other times are fine
        (LATER, []),
    ],
)
def test_what_the_later_reply_check_finds(reply: str, found: list[str]) -> None:
    lang, script = language.detect(NEXT), language.script(NEXT)
    assert client_reply.problems(reply, NEXT, lang, script, FIRST) == found
    assert client_reply.problems(reply, NEXT, lang, script, None) == []  # a first reply may greet


def test_personal_keeps_its_own_style_in_later_replies(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    factory.scripts["primary"] = [FakeTurn(text="Салом! 11:00 да."), FakeTurn(text="Салом! 11:00 да.")]
    setup_chat(app_client, me, with_backup=False)
    conversation = new_conversation(app_client, me, ws_id)
    for text in ("Салом", "Яна салом"):
        posted = send(app_client, me, ws_id, conversation, text).json()
        reply = wait_reply(app_client, me, ws_id, conversation, posted["assistant_message_id"])
    assert reply["content"] == "Салом! 11:00 да."  # the owner's chat is not checked
    assert "This is not the first reply" not in factory.requests("primary")[-1].system


# -------------------------------------------------------- no price in a reply to a client (D-84)

PRICED = "Канада визаси 1 500 000 сўм туради. Сафардан мақсадингиз нима?"
NO_PRICE_REPLY = (
    "Хизматларимиз нархини офисдаги маслаҳатда мутахассис менежерларимиз айтиб беришади. "
    "Эртага 11:00 ёки 15:00 да келасизми?"
)


@pytest.mark.parametrize(
    ("reply", "found"),
    [
        (PRICED, ["price"]),
        ("Narxi 500 $ dan boshlanadi.", ["price"]),
        ("Xizmat 300 dollor turadi.", ["price"]),
        ("Konsultatsiya 200 ming so‘m.", ["price"]),
        ("Konsultatsiya 200000 som.", ["price"]),
        ("Стоимость от 400 USD.", ["price"]),
        ("Это стоит 30 тысяч рублей.", ["price"]),
        ("Сейчас скидка 10% до конца месяца.", ["price"]),
        ("It costs 250 euro.", ["price"]),
        (NO_PRICE_REPLY, []),
        ("Стоимость наших услуг назовут менеджеры-специалисты на консультации в офисе.", []),
        ("Our specialist managers will tell you the cost at a consultation in the office.", []),
        ("Эртага 11:00 ёки 15:00 да келасизми?", []),  # times are not a price
    ],
)
def test_what_the_price_check_finds(reply: str, found: list[str]) -> None:
    assert client_reply.problems(reply, "нархи қанча?", "uz", None) == found


@pytest.mark.parametrize(
    "question",
    [
        "Канадага визанинг нархи қанча?",
        "Kanadaga viza necha pul?",
        "Сколько стоит виза в Канаду?",
        "How much is a visa to Canada?",
    ],
)
def test_a_price_is_never_named_to_a_client(
    app_client: TestClient, me: Device, factory: ScriptedFactory, question: str
) -> None:
    factory.scripts["primary"] = [FakeTurn(text="Виза 120 $ туради."), FakeTurn(text=NO_PRICE_REPLY)]
    _, reply = _client_chat(app_client, me, question)
    assert reply["content"] == NO_PRICE_REPLY
    assert reply["used"]["client_check"]["rejected"][0] == "price"
    second = factory.requests("primary")[-1].system
    assert "Do not name any price" in second and "specialist managers" in second
    assert "Never name a price" in factory.requests("primary")[0].system


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Канадага визанинг нархи қанча?", client_reply.NO_PRICE["uz-cyrl"]),
        ("Kanadaga viza necha pul?", client_reply.NO_PRICE["uz"]),
        ("Сколько стоит виза в Канаду?", client_reply.NO_PRICE["ru"]),
        ("How much is a visa to Canada?", client_reply.NO_PRICE["en"]),
    ],
)
def test_a_second_priced_reply_loses_the_price_and_sends_to_the_managers(
    app_client: TestClient, me: Device, factory: ScriptedFactory, question: str, expected: str
) -> None:
    priced = "Visa 120 $. 11:00 / 15:00?"  # no words of any language: only the price is wrong
    factory.scripts["primary"] = [FakeTurn(text=priced), FakeTurn(text=priced)]
    _, reply = _client_chat(app_client, me, question)
    assert "$" not in reply["content"] and "120" not in reply["content"]
    assert reply["content"].endswith(expected)
    assert reply["used"]["client_check"]["trimmed"] is True


def test_the_managers_phrase_is_not_added_twice() -> None:
    reply = "Нархи 100 $. " + NO_PRICE_REPLY
    assert client_reply.without_prices(reply, "uz", "cyrl") == NO_PRICE_REPLY


def test_the_owner_still_sees_prices_in_personal(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    factory.scripts["primary"] = [FakeTurn(text=PRICED)]
    setup_chat(app_client, me, with_backup=False)
    conversation = new_conversation(app_client, me, ws_id)
    posted = send(app_client, me, ws_id, conversation, "Канада визаси нархи қанча?").json()
    reply = wait_reply(app_client, me, ws_id, conversation, posted["assistant_message_id"])
    assert reply["content"] == PRICED  # the price list in the profile stays for the owner
    assert len(factory.requests("primary")) == 1
