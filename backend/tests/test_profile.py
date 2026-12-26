"""L-2 profiles (D-66): the owner's profile only in Personal, DREAMS everywhere, in the real text sent
to the model (chat and live conversation); the filter by values; versions and rollback; the
questionnaire without a model; size limits; encryption at rest; the Journal without profile text.
Fake providers, synthetic data only."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.platform.secrets import MemorySecretStore
from app.profile import fields as pf
from app.voice.fake import FakeRealtimeFactory
from tests.chat_helpers import (
    ScriptedFactory,
    add_provider,
    new_conversation,
    send,
    setup_chat,
    wait_follow_up_done,
    wait_reply,
)
from tests.conftest import Device, FakeClock, make_settings, pair_device

API = "/api/v1/profile"
# Markers of the owner's own profile: none of them may reach a workspace other than Personal.
OWNER = {
    "name": "Тестовое-Имя-Владельца",
    "address": "на ты, по имени",
    "work_hours": "пн–сб 9:00–19:00 МЕТКА-ЧАСОВ",
    "priorities": "МЕТКА-ПРИОРИТЕТА: запуск CRM",
}
# The form starts with «Запреты» filled in (``GET /profile``) and sends it back with the rest.
DREAMS = {
    **pf.DEFAULTS["dreams"],
    "services": "Шенген, США, Великобритания МЕТКА-УСЛУГ",
    "average_check": "1 200 USD",
    "study_prices": "Германия — бакалавриат — 1 500 USD МЕТКА-ЦЕН-СТУДЕНТА",
    "university_commissions": "Вуз-тест — 10% от оплаты за год МЕТКА-КОМИССИИ",
}


@pytest.fixture
def factory() -> ScriptedFactory:
    return ScriptedFactory()


@pytest.fixture
def realtime() -> FakeRealtimeFactory:
    return FakeRealtimeFactory()


@pytest.fixture
def app_client(
    data_dir: Path, clock: FakeClock, factory: ScriptedFactory, realtime: FakeRealtimeFactory
) -> Iterator[TestClient]:
    app = create_app(
        make_settings(data_dir),
        secret_store=MemorySecretStore(),
        clock=clock,
        provider_factory=factory,
        talk_factory=realtime,
    )
    with TestClient(app) as client:
        yield client


@pytest.fixture
def me(app_client: TestClient) -> Device:
    return pair_device(app_client, "Laptop")


@pytest.fixture
def personal(app_client: TestClient, me: Device) -> str:
    items = app_client.get("/api/v1/workspaces", headers=me.headers).json()["items"]
    return str(next(w["id"] for w in items if w["kind"] == "personal"))


def _workspace(client: TestClient, me: Device, name: str, pii: bool) -> str:
    created = client.post(
        "/api/v1/workspaces", json={"name": name, "contains_client_pii": pii}, headers=me.headers
    )
    assert created.status_code == 201, created.text
    workspace = str(created.json()["id"])
    client.put(
        f"/api/v1/workspaces/{workspace}/providers", json={"provider_ids": ["primary"]}, headers=me.headers
    )
    return workspace


def _put(client: TestClient, me: Device, profile: str, values: dict[str, str]) -> Any:
    return client.put(f"{API}/{profile}", json={"fields": values}, headers=me.headers)


def _system(
    client: TestClient, me: Device, factory: ScriptedFactory, workspace: str, text: str = "Как меня зовут?"
) -> str:
    conversation = new_conversation(client, me, workspace)
    posted = send(client, me, workspace, conversation, text)
    assert posted.status_code == 202, posted.text
    wait_reply(client, me, workspace, conversation, posted.json()["assistant_message_id"])
    wait_follow_up_done(client)
    return str(factory.requests("primary")[-1].system or "")


def _journal(client: TestClient, me: Device, action: str) -> list[dict[str, Any]]:
    items = client.get("/api/v1/audit", params={"action": action}, headers=me.headers).json()["items"]
    return list(items)


def _owner_markers_in(text: str) -> list[str]:
    return [value for value in ("Тестовое-Имя-Владельца", "МЕТКА-ЧАСОВ", "МЕТКА-ПРИОРИТЕТА") if value in text]


# ---------------------------------------------------------------- who sees what (D-66)


def test_owner_profile_only_in_personal_dreams_everywhere_in_the_real_chat_request(
    app_client: TestClient, me: Device, personal: str, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    assert "<owner_profile>" not in _system(app_client, me, factory, personal)  # nothing saved yet
    assert _put(app_client, me, "owner", OWNER).status_code == 200
    assert _put(app_client, me, "dreams", DREAMS).status_code == 200
    test_r1 = _workspace(app_client, me, "Тест-R1", pii=False)
    clients = _workspace(app_client, me, "Клиенты-тест", pii=True)

    system = _system(app_client, me, factory, personal)
    assert "<owner_profile>" in system and "<company_profile>" in system
    assert len(_owner_markers_in(system)) == 3 and "МЕТКА-УСЛУГ" in system
    # next to the instructions, before the current context and outside <memory>
    assert system.index("</company_profile>") < system.index("## Current context")
    assert "never invent" in system and "binding" in system
    # the owner gets the universities' commissions in Personal, marked as a trade secret
    assert "not a topic at all" not in system  # the client-workspace rule is not for the owner
    assert "МЕТКА-КОМИССИИ" in system and "trade secret" in system and "МЕТКА-ЦЕН-СТУДЕНТА" in system

    for workspace in (test_r1, clients):
        system = _system(app_client, me, factory, workspace)
        assert _owner_markers_in(system) == [] and "<owner_profile>" not in system
        assert "<company_profile>" in system and "МЕТКА-УСЛУГ" in system
        assert "Никаких гарантий визы" in system  # «Запреты» filled in from the start (D-66)
        # «Учёба за рубежом»: both incomes per student reach the model, each under its own label
        assert "Study abroad: service prices for students" in system and "МЕТКА-ЦЕН-СТУДЕНТА" in system
        # the universities' commissions are a trade secret: never in a client or test workspace, and the
        # topic itself is closed there: one neutral answer, no «secret» or «not disclosed» (owner's L-2 check)
        assert "По оплате вуза подробно подскажет менеджер" in system and "not a topic at all" in system
        assert "МЕТКА-КОМИССИИ" not in system and "commission terms" not in system


def test_live_conversation_gets_the_same_split(
    app_client: TestClient, me: Device, personal: str, realtime: FakeRealtimeFactory
) -> None:
    add_provider(app_client, me, "open-ai")
    _put(app_client, me, "owner", OWNER)
    _put(app_client, me, "dreams", DREAMS)
    test_r1 = _workspace(app_client, me, "Тест-R1", pii=False)

    def instructions(workspace: str) -> str:
        with app_client.websocket_connect("/api/v1/voice/talk") as ws:
            ws.send_json(
                {"type": "auth", "token": me.session_token, "workspace_id": workspace, "language": "ru"}
            )
            assert ws.receive_json()["type"] == "ready"
            assert realtime.last is not None
            text = str(realtime.last.sent[0]["session"]["instructions"])
            ws.send_json({"type": "end"})  # the conversation ends as on the phone, or the app cannot stop
            while ws.receive_json()["type"] != "end":
                pass
            return text

    text = instructions(personal)
    assert "<owner_profile>" in text and len(_owner_markers_in(text)) == 3 and "МЕТКА-УСЛУГ" in text
    assert "МЕТКА-КОМИССИИ" in text and "not a topic at all" not in text  # the owner talks about it freely
    text = instructions(test_r1)
    assert _owner_markers_in(text) == [] and "<company_profile>" in text and "МЕТКА-УСЛУГ" in text
    assert (
        "МЕТКА-КОМИССИИ" not in text and "МЕТКА-ЦЕН-СТУДЕНТА" in text
    )  # the secret stays out of the voice too
    # and the voice gives the same neutral answer, never «secret» or «not disclosed»
    assert "По оплате вуза подробно подскажет менеджер" in text


def test_a_profile_that_cannot_be_read_does_not_stop_the_chat(
    app_client: TestClient, me: Device, personal: str, factory: ScriptedFactory, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    _put(app_client, me, "owner", OWNER)
    with sqlite3.connect(data_dir / "jarvis.db") as raw:
        raw.execute("UPDATE profile_versions SET fields_enc = 'v1:broken'")
    system = _system(app_client, me, factory, personal)
    assert "<owner_profile>" not in system and "## Current context" in system


# ---------------------------------------------------------------- the filter (D-66)


REFUSED = [
    ("passport", "паспорт клиента AB1234567"),
    ("pinfl", "ПИНФЛ 31234567890123"),
    ("card", "оплата картой 4111 1111 1111 1111"),
    ("password", "пароль: test-not-real-123"),
    ("password", "PIN: 4821"),
    ("password", "пин-код — 1234"),
    ("password", "parolim: test-not-real"),
    ("password", "password = test-not-real"),
    ("key", "ключ sk-test-not-real-0123456789abcdef"),
    ("token", "токен Zx81Qw93Er72Ty65Ui54Op43As32Df21Gh10"),
]
PASSES = [
    "не спрашивай мой пароль",
    "паспорт клиента не храним",
    "ключевые клиенты",
    "пинать задачи не надо, пинг раз в день",
    "оплата картой",
    "помогаем собрать документы: паспорт, справка; оплата картой",
    "телефон +998 00 200 00 00",
    "4111 1111 1111 1112",  # 16 digits with a wrong check digit
]


@pytest.mark.parametrize(("reason", "text"), REFUSED)
def test_values_are_refused(reason: str, text: str) -> None:
    assert pf.forbidden(text) == reason


@pytest.mark.parametrize("text", PASSES)
def test_words_without_values_pass(text: str) -> None:
    assert pf.forbidden(text) is None


def test_a_refused_form_saves_nothing_and_the_text_goes_nowhere(
    app_client: TestClient, me: Device, data_dir: Path
) -> None:
    for field, text, reason in (
        ("priorities", "пароль: test-not-real-123", "password"),
        ("name", "паспорт клиента AB1234567", "passport"),
        ("priorities", "ключ sk-test-not-real-0123456789abcdef", "key"),
    ):
        response = _put(app_client, me, "owner", {**OWNER, field: text})
        assert response.status_code == 422
        assert response.json()["error"]["details"] == {"profile": "owner", "field": field, "reason": reason}
        assert text not in response.text
    assert app_client.get(API, headers=me.headers).json()["owner"]["version"] is None
    refusals = _journal(app_client, me, "profile.rejected")
    assert [row["data"]["reason"] for row in refusals] == ["key", "passport", "password"]
    assert all(row["decision"] == "deny" for row in refusals)
    _nowhere(data_dir, ["test-not-real-123", "AB1234567", "sk-test-not-real"])


def _nowhere(data_dir: Path, texts: list[str]) -> None:
    """None of ``texts`` in the database file or the server log."""
    files = [data_dir / "jarvis.db", *data_dir.glob("jarvis.db-wal"), *(data_dir / "logs").glob("*")]
    for path in files:
        if path.is_file():
            content = path.read_bytes()
            for text in texts:
                assert text.encode() not in content, (path.name, text)


def test_words_alone_are_saved(app_client: TestClient, me: Device) -> None:
    response = _put(
        app_client,
        me,
        "dreams",
        {
            "services": "помогаем собрать документы: паспорт, справка; оплата картой",
            "phone": "+998 00 200 00 00",
        },
    )
    assert response.status_code == 200, response.text
    response = _put(app_client, me, "owner", {"priorities": "не спрашивай мой пароль"})
    assert response.status_code == 200 and response.json()["version"] == 1


# ---------------------------------------------------------------- versions, rollback, the Journal


def test_versions_rollback_and_the_journal_without_text(app_client: TestClient, me: Device) -> None:
    # «Запреты» is filled in before the first save; the form sends it with the rest
    start = app_client.get(API, headers=me.headers).json()["dreams"]
    assert start["version"] is None
    assert start["fields"] == {"prohibitions": "Никаких гарантий визы и обещаний за посольство"}
    first = _put(
        app_client, me, "dreams", {**start["fields"], "services": "Шенген", "goals_2027": "ЦЕЛЬ-ОДИН"}
    ).json()
    assert first["version"] == 1 and first["saved"]
    assert first["fields"]["prohibitions"] == "Никаких гарантий визы и обещаний за посольство"
    second = _put(app_client, me, "dreams", {**first["fields"], "goals_2027": "ЦЕЛЬ-ДВА"}).json()
    assert second["version"] == 2
    same = _put(app_client, me, "dreams", second["fields"]).json()
    assert same["version"] == 2 and not same["saved"]  # nothing changed: no new version

    rolled = app_client.post(f"{API}/dreams/rollback", json={"version": 1}, headers=me.headers).json()
    assert rolled["version"] == 3 and rolled["fields"]["goals_2027"] == "ЦЕЛЬ-ОДИН"
    history = app_client.get(f"{API}/dreams/versions", headers=me.headers).json()["items"]
    assert [(v["version"], v["status"], v["source"]) for v in history] == [
        (3, "active", "rollback:1"),
        (2, "superseded", "settings"),
        (1, "superseded", "settings"),
    ]
    assert history[1]["changed_fields"] == ["goals_2027"]

    updated = _journal(app_client, me, "profile.updated")
    assert [row["data"]["version"] for row in updated] == [2, 1]
    assert updated[0]["data"]["fields"] == ["goals_2027"]
    [rollback] = _journal(app_client, me, "profile.rolled_back")
    assert rollback["data"]["to_version"] == 1 and rollback["data"]["version"] == 3
    whole = app_client.get("/api/v1/audit", params={"limit": 200}, headers=me.headers).text
    assert "ЦЕЛЬ-ОДИН" not in whole and "ЦЕЛЬ-ДВА" not in whole and "Шенген" not in whole


def test_a_rollback_to_a_version_that_is_in_use_is_refused(app_client: TestClient, me: Device) -> None:
    _put(app_client, me, "owner", {"name": "А"})
    response = app_client.post(f"{API}/owner/rollback", json={"version": 1}, headers=me.headers)
    assert response.status_code == 409


def test_over_the_limit_nothing_is_cut_and_the_field_is_named(app_client: TestClient, me: Device) -> None:
    response = _put(app_client, me, "owner", {"name": "я" * 101})
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {
        "profile": "owner",
        "field": "name",
        "limit": 100,
        "used": 101,
    }
    many = {field.key: "д" * field.limit for field in pf.DREAMS_FIELDS}
    response = _put(app_client, me, "dreams", many)
    details = response.json()["error"]["details"]
    assert details == {
        "profile": "dreams",
        "field": "total",
        "limit": 8000,
        "used": sum(map(len, many.values())),
    }
    assert app_client.get(API, headers=me.headers).json()["dreams"]["version"] is None


def test_the_profile_is_encrypted_at_rest(app_client: TestClient, me: Device, data_dir: Path) -> None:
    _put(app_client, me, "owner", OWNER)
    with sqlite3.connect(data_dir / "jarvis.db") as raw:
        raw.execute("PRAGMA wal_checkpoint(FULL)")
        [stored] = raw.execute("SELECT fields_enc FROM profile_versions").fetchone()
    assert stored.startswith("v1:")
    _nowhere(data_dir, ["Тестовое-Имя-Владельца", "МЕТКА-ПРИОРИТЕТА"])


# ---------------------------------------------------------------- the questionnaire


def _step(client: TestClient, me: Device, how: str, **body: Any) -> Any:
    return client.post(f"{API}/interview/{how}", json=body or None, headers=me.headers)


def test_the_questionnaire_asks_one_by_one_with_skip_and_back(
    app_client: TestClient, me: Device, personal: str, factory: ScriptedFactory
) -> None:
    state = _step(app_client, me, "start").json()
    assert (state["status"], state["step"], state["field"]) == ("asking", 0, "name")
    state = _step(app_client, me, "answer", text="Тестовое-Имя-Владельца").json()
    assert (state["step"], state["field"]) == (1, "address")
    state = _step(app_client, me, "skip").json()["interview"]
    assert state["field"] == "languages"
    state = _step(app_client, me, "back").json()["interview"]
    assert state["field"] == "address"
    state = _step(app_client, me, "back").json()["interview"]
    assert (
        state["field"] == "name" and state["value"] == "Тестовое-Имя-Владельца"
    )  # the answer is shown again

    # a refused answer is stored nowhere and the same question is asked again
    _step(app_client, me, "skip")
    response = _step(app_client, me, "answer", text="оплата картой 4111 1111 1111 1111")
    assert response.status_code == 422 and response.json()["error"]["details"]["reason"] == "card"
    state = app_client.get(API, headers=me.headers).json()["interview"]
    assert state["field"] == "address" and "4111" not in str(state)

    # the draft is not given to the model before «Подтвердить»
    setup_chat(app_client, me, with_backup=False)
    asked = len(factory.requests("primary"))
    assert "Тестовое-Имя-Владельца" not in _system(app_client, me, factory, personal)
    done = _step(app_client, me, "finish").json()
    assert done["interview"]["status"] == "review"
    assert done["interview"]["answers"]["owner"] == {"name": "Тестовое-Имя-Владельца"}
    confirmed = _step(app_client, me, "confirm").json()
    assert confirmed["owner"]["version"] == 1 and confirmed["dreams"]["version"] == 1
    assert confirmed["interview"]["status"] == "none"
    assert "Тестовое-Имя-Владельца" in _system(app_client, me, factory, personal)
    rows = _journal(app_client, me, "profile.confirmed")
    assert sorted(row["data"]["profile"] for row in rows) == ["dreams", "owner"]
    assert all(row["data"]["source"] == "interview" for row in rows)
    # the questionnaire itself never asked a model: only the two chat answers did
    assert len(factory.requests("primary")) == asked + 2


def test_a_left_questionnaire_goes_on_and_cancel_changes_nothing(
    app_client: TestClient, me: Device, clock: FakeClock
) -> None:
    _put(app_client, me, "owner", {"name": "Было"})
    _step(app_client, me, "start")
    _step(app_client, me, "answer", text="Стало")
    _step(app_client, me, "answer", text="на Вы")
    state = _step(app_client, me, "start").json()  # «Заполнить анкетой» again: from where it stopped
    assert state["step"] == 2 and state["field"] == "languages"
    after = _step(app_client, me, "discard").json()
    assert after["owner"]["fields"]["name"] == "Было" and after["owner"]["version"] == 1
    assert after["interview"]["status"] == "none"
    assert len(_journal(app_client, me, "profile.draft_discarded")) == 1


def test_a_draft_expires_after_7_days(app_client: TestClient, me: Device, data_dir: Path) -> None:
    _step(app_client, me, "start")
    _step(app_client, me, "answer", text="Имя")
    with sqlite3.connect(data_dir / "jarvis.db") as raw:
        raw.execute("UPDATE profile_versions SET expires_at = '2000-01-01T00:00:00.000Z'")
    assert app_client.get(API, headers=me.headers).json()["interview"]["status"] == "none"
    assert _step(app_client, me, "start").json()["step"] == 0


def test_the_draft_never_takes_an_answer_over_the_limits_and_confirm_names_the_size(
    app_client: TestClient, me: Device
) -> None:
    """Owner's L2-3 (2026-12-22): «Запреты» was taken into the draft, then «Подтвердить» was refused
    for the whole DREAMS profile with no size shown. Now each answer is checked as it will be
    confirmed, and a refused «Подтвердить» names the profile, the size and the limit."""
    start = app_client.get(API, headers=me.headers).json()["dreams"]["fields"]
    _step(app_client, me, "start")
    _step(app_client, me, "answer", text="Имя-Тест")
    while app_client.get(API, headers=me.headers).json()["interview"]["field"] != "phone":
        _step(app_client, me, "skip")

    # a field over its own limit: «Сократите до 200 знаков», with the size now
    response = _step(app_client, me, "answer", text="7" * 201)
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {
        "profile": "dreams",
        "field": "phone",
        "limit": 200,
        "used": 201,
    }
    phones = "+998 00 000-00-01, +998 00 000-00-02, +998 00 000-00-03, +998 00 000-00-04"  # four numbers fit
    assert _step(app_client, me, "answer", text=phones).json()["field"] == "goals_2027"

    # meanwhile the form fills DREAMS almost to the limit
    base = {
        **start,
        "services": "у" * 1200,
        "stages": "э" * 800,
        "goals_2027": "ц" * 800,
        "price_list": "р" * 1500,
        "study_prices": "с" * 1000,
        "university_commissions": "в" * 1000,
        "client_documents": "д" * 1000,
        "timelines": "т" * 600,
    }
    base["countries"] = "к" * (7960 - sum(map(len, base.values())))
    assert _put(app_client, me, "dreams", base).status_code == 200

    # an answer that would make the overfull profile bigger is refused and not kept in the draft
    while app_client.get(API, headers=me.headers).json()["interview"]["field"] != "office_hours":
        _step(app_client, me, "skip")  # to a field that is still empty
    response = _step(app_client, me, "answer", text="п" * 10)
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {
        "profile": "dreams",
        "field": "total",
        "limit": 8000,
        "used": 7960 + len(phones) + 10,
    }
    state = app_client.get(API, headers=me.headers).json()["interview"]
    assert state["field"] == "office_hours" and "office_hours" not in state["answers"]["dreams"]

    # the draft card shows how full each profile will be; «Подтвердить» is refused with the size
    state = _step(app_client, me, "finish").json()["interview"]
    assert state["used"]["dreams"] == 7960 + len(phones) and state["limits"] == {
        "owner": 3000,
        "dreams": 8000,
    }
    response = _step(app_client, me, "confirm")
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {
        "profile": "dreams",
        "field": "total",
        "limit": 8000,
        "used": 7960 + len(phones),
    }
    after = app_client.get(API, headers=me.headers).json()
    assert after["owner"]["version"] is None  # nothing is saved, not even the owner's part
    assert after["dreams"]["version"] == 1 and after["interview"]["status"] == "review"

    # «Исправить»: an answer that makes the draft smaller is taken even while it is still over
    _step(app_client, me, "edit")
    while app_client.get(API, headers=me.headers).json()["interview"]["field"] != "phone":
        _step(app_client, me, "skip")
    assert _step(app_client, me, "answer", text=phones[:60]).json()["field"] == "goals_2027"
    still = 7960 + 60
    assert _step(app_client, me, "finish").json()["interview"]["used"]["dreams"] == still
    assert _step(app_client, me, "confirm").json()["error"]["details"]["used"] == still
    _step(app_client, me, "edit")
    while app_client.get(API, headers=me.headers).json()["interview"]["field"] != "phone":
        _step(app_client, me, "skip")
    _step(app_client, me, "answer", text="+998 00 000-00-01")  # now it fits
    _step(app_client, me, "finish")
    confirmed = _step(app_client, me, "confirm").json()
    assert confirmed["dreams"]["version"] == 2 and confirmed["owner"]["version"] == 1


def test_finish_early_then_confirm_keeps_every_skipped_field(app_client: TestClient, me: Device) -> None:
    """Owner's L-2 check: after an early «Закончить» the remaining questions show «пропущено»;
    «Подтвердить» changes only the answered fields, every skipped one keeps its saved value."""
    start = app_client.get(API, headers=me.headers).json()["dreams"]["fields"]
    _put(app_client, me, "owner", {"name": "Было-Имя", "style": "Кратко", "priorities": "Приоритет-1"})
    _put(app_client, me, "dreams", {**start, "services": "Канада", "average_check": "900 USD"})
    _step(app_client, me, "start")
    _step(app_client, me, "answer", text="Новое-Имя")
    state = _step(app_client, me, "finish").json()["interview"]
    assert state["status"] == "review" and state["answers"] == {"owner": {"name": "Новое-Имя"}, "dreams": {}}
    after = _step(app_client, me, "confirm").json()
    assert after["owner"]["fields"] == {"name": "Новое-Имя", "style": "Кратко", "priorities": "Приоритет-1"}
    assert after["owner"]["version"] == 2
    assert after["dreams"]["fields"] == {**start, "services": "Канада", "average_check": "900 USD"}
    assert after["dreams"]["version"] == 1  # nothing answered for DREAMS: no new version
