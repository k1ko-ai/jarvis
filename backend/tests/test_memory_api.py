"""Phase 3 part 2: the memory API (list, add, versioned edit, status, delete, review, forget,
export, summary) and the chat commands "forget", "what do you remember" and "outdated".
Fake providers and synthetic data only."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.memory import commands
from app.platform.secrets import MemorySecretStore
from tests.chat_helpers import ScriptedFactory, new_conversation, send, setup_chat, wait_reply
from tests.conftest import Device, FakeClock, make_settings, pair_device
from tests.memory_helpers import HashEmbedder


@pytest.fixture
def factory() -> ScriptedFactory:
    return ScriptedFactory()


@pytest.fixture
def app_client(data_dir: Path, clock: FakeClock, factory: ScriptedFactory) -> Iterator[TestClient]:
    app = create_app(
        make_settings(data_dir),
        secret_store=MemorySecretStore(),
        clock=clock,
        provider_factory=factory,
        embedder=HashEmbedder(),
    )
    with TestClient(app) as client:
        yield client


@pytest.fixture
def me(app_client: TestClient) -> Device:
    return pair_device(app_client, "Laptop")


def _workspaces(client: TestClient, me: Device) -> dict[str, str]:
    items = client.get("/api/v1/workspaces", headers=me.headers).json()["items"]
    return {w["kind"]: w["id"] for w in items}


@pytest.fixture
def ws(app_client: TestClient, me: Device) -> str:
    return _workspaces(app_client, me)["personal"]


def _h(me: Device, ws: str) -> dict[str, str]:
    return {**me.headers, "X-Workspace-Id": ws}


def _add(client: TestClient, me: Device, ws: str, content: str, **extra: Any) -> dict[str, Any]:
    response = client.post("/api/v1/memory", json={"content": content, **extra}, headers=_h(me, ws))
    assert response.status_code == 201, response.text
    return dict(response.json())


def _list(client: TestClient, me: Device, ws: str, **params: str) -> list[dict[str, Any]]:
    response = client.get("/api/v1/memory", params=params, headers=_h(me, ws))
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def _audit_actions(data_dir: Path) -> list[str]:
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        return [r[0] for r in connection.execute("SELECT action FROM audit_log ORDER BY rowid")]


# ---------------------------------------------------------------- API


def test_add_list_and_search(app_client: TestClient, me: Device, ws: str) -> None:
    added = _add(
        app_client, me, ws, "Склад компании Бета находится в Самарканде", kind="fact", category="business"
    )
    assert added["action"] == "created"
    assert added["item"]["source_type"] == "user_explicit" and added["item"]["status"] == "active"
    _add(app_client, me, ws, "Я предпочитаю короткие ответы", kind="preference")

    assert len(_list(app_client, me, ws)) == 2
    assert [i["kind"] for i in _list(app_client, me, ws, kind="preference")] == ["preference"]
    found = _list(app_client, me, ws, q="Самарканде")
    assert found and found[0]["content"].startswith("Склад компании Бета")
    assert _list(app_client, me, ws, category="knowledge") == []


def test_add_rejects_secrets_and_client_identifiers(app_client: TestClient, me: Device, ws: str) -> None:
    secret = app_client.post(
        "/api/v1/memory", json={"content": "пароль от почты: Hunter2-Strong!"}, headers=_h(me, ws)
    )
    assert secret.status_code == 422 and secret.json()["error"]["code"] == "memory_secret"
    passport = app_client.post(
        "/api/v1/memory", json={"content": "Паспорт клиента AA1234567"}, headers=_h(me, ws)
    )
    assert passport.status_code == 422 and passport.json()["error"]["code"] == "memory_client_identifier"
    assert _list(app_client, me, ws) == []


def test_duplicate_add_creates_no_second_item(app_client: TestClient, me: Device, ws: str) -> None:
    _add(app_client, me, ws, "Встречи с командой по понедельникам в десять")
    again = _add(app_client, me, ws, "Встречи с командой по понедельникам в десять")
    assert again["action"] == "duplicate"
    assert len(_list(app_client, me, ws)) == 1


def test_edit_creates_a_version_with_history(
    app_client: TestClient, me: Device, ws: str, data_dir: Path
) -> None:
    first = _add(app_client, me, ws, "Офис находится на улице Навои")["item"]
    edited = app_client.patch(
        f"/api/v1/memory/{first['id']}", json={"content": "Офис переехал на улицу Бабура"}, headers=_h(me, ws)
    )
    assert edited.status_code == 200, edited.text
    new = edited.json()
    assert new["supersedes_id"] == first["id"] and new["status"] == "active"

    detail = app_client.get(f"/api/v1/memory/{new['id']}", headers=_h(me, ws)).json()
    assert [v["content"] for v in detail["versions"]] == [
        "Офис переехал на улицу Бабура",
        "Офис находится на улице Навои",
    ]
    assert detail["versions"][1]["status"] == "superseded"
    # the old version's page shows the newer one too
    old = app_client.get(f"/api/v1/memory/{first['id']}", headers=_h(me, ws)).json()
    assert [v["id"] for v in old["versions"]] == [new["id"], first["id"]]

    assert [i["content"] for i in _list(app_client, me, ws)] == ["Офис переехал на улицу Бабура"]
    assert len(_list(app_client, me, ws, status="superseded")) == 1
    again = app_client.patch(f"/api/v1/memory/{first['id']}", json={"content": "ещё раз"}, headers=_h(me, ws))
    assert again.status_code == 422 and again.json()["error"]["code"] == "memory_not_editable"
    assert "memory.edit" in _audit_actions(data_dir)


def test_edit_cannot_smuggle_a_secret(app_client: TestClient, me: Device, ws: str) -> None:
    item = _add(app_client, me, ws, "Логин от CRM у меня admin")["item"]
    response = app_client.patch(
        f"/api/v1/memory/{item['id']}", json={"content": "пароль от CRM: Hunter2-Strong!"}, headers=_h(me, ws)
    )
    assert response.status_code == 422 and response.json()["error"]["code"] == "memory_secret"
    assert [i["content"] for i in _list(app_client, me, ws)] == ["Логин от CRM у меня admin"]


def test_status_changes_and_feedback(app_client: TestClient, me: Device, ws: str, data_dir: Path) -> None:
    item = _add(app_client, me, ws, "Поставщик бумаги компания Гамма")["item"]
    outdated = app_client.post(
        f"/api/v1/memory/{item['id']}/status", json={"status": "outdated"}, headers=_h(me, ws)
    )
    assert outdated.status_code == 200 and outdated.json()["status"] == "outdated"
    assert _list(app_client, me, ws, status="active") == []
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        feedback = connection.execute("SELECT kind, content FROM feedback_events").fetchall()
    assert feedback == [("correction", f"memory:{item['id']} outdated")]  # no memory text in it

    back = app_client.post(
        f"/api/v1/memory/{item['id']}/status", json={"status": "active"}, headers=_h(me, ws)
    )
    assert back.json()["status"] == "active"
    twice = app_client.post(
        f"/api/v1/memory/{item['id']}/status", json={"status": "active"}, headers=_h(me, ws)
    )
    assert twice.status_code == 422


def test_soft_delete_hides_from_both_searches_and_hard_delete_removes_rows(
    app_client: TestClient, me: Device, ws: str, data_dir: Path
) -> None:
    """Acceptance 4: a removed fact is found by neither full-text nor vector search."""
    first = _add(app_client, me, ws, "Код домофона на даче сорок два")["item"]
    newer = app_client.patch(
        f"/api/v1/memory/{first['id']}",
        json={"content": "Код домофона на даче сорок три"},
        headers=_h(me, ws),
    ).json()

    deleted = app_client.delete(f"/api/v1/memory/{newer['id']}", headers=_h(me, ws))
    assert deleted.json() == {"deleted": 2, "hard": False}  # the older wording goes too
    assert _list(app_client, me, ws, q="домофона") == []
    rows = _list(app_client, me, ws, status="deleted")
    assert {r["content"] for r in rows} == {"[удалено]"}
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        assert connection.execute("SELECT count(*) FROM memory_embeddings").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM memory_fts").fetchone() == (0,)

    hard = app_client.delete(f"/api/v1/memory/{newer['id']}", params={"hard": "true"}, headers=_h(me, ws))
    assert hard.json() == {"deleted": 2, "hard": True}
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        assert connection.execute("SELECT count(*) FROM memory_items").fetchone() == (0,)
    assert app_client.get(f"/api/v1/memory/{newer['id']}", headers=_h(me, ws)).status_code == 404


def test_review_queue_and_forget_candidates(app_client: TestClient, me: Device, ws: str) -> None:
    item = _add(app_client, me, ws, "Бухгалтер компании Дельта Анвар")["item"]
    app_client.post(f"/api/v1/memory/{item['id']}/status", json={"status": "outdated"}, headers=_h(me, ws))
    assert app_client.get("/api/v1/memory/review", headers=_h(me, ws)).json()["items"] == []

    candidates = app_client.post(
        "/api/v1/memory/forget", json={"query": "бухгалтер Дельта"}, headers=_h(me, ws)
    )
    assert [c["id"] for c in candidates.json()["items"]] == [item["id"]]
    assert len(_list(app_client, me, ws, status="outdated")) == 1  # nothing deleted


def test_export_json_and_markdown_are_audited(
    app_client: TestClient, me: Device, ws: str, data_dir: Path
) -> None:
    _add(app_client, me, ws, "Любимый чай зелёный", kind="preference")
    as_json = app_client.get("/api/v1/memory/export", params={"format": "json"}, headers=_h(me, ws))
    assert as_json.status_code == 200 and "attachment" in as_json.headers["content-disposition"]
    assert as_json.json()["items"][0]["content"] == "Любимый чай зелёный"
    as_md = app_client.get("/api/v1/memory/export", params={"format": "md"}, headers=_h(me, ws))
    assert "Любимый чай зелёный" in as_md.text and as_md.text.startswith("# JARVIS memory")
    assert _audit_actions(data_dir).count("memory.export") == 2


def test_summary_counts(app_client: TestClient, me: Device, ws: str) -> None:
    _add(app_client, me, ws, "Номер кабинета триста пять")
    summary = app_client.get("/api/v1/memory/summary", headers=_h(me, ws)).json()
    assert summary["available"] is True and summary["encrypted"] is True
    assert summary["counts"]["active"] == 1 and summary["last_written_at"]


def test_memory_routes_are_workspace_scoped(app_client: TestClient, me: Device, ws: str) -> None:
    item = _add(app_client, me, ws, "Секретный проект называется Орион")["item"]
    business = app_client.post("/api/v1/workspaces", json={"name": "Бизнес"}, headers=me.headers)
    assert business.status_code == 201, business.text
    other = business.json()["id"]
    assert _list(app_client, me, other) == []
    assert _list(app_client, me, other, q="Орион") == []
    assert app_client.get(f"/api/v1/memory/{item['id']}", headers=_h(me, other)).status_code == 404
    assert app_client.delete(f"/api/v1/memory/{item['id']}", headers=_h(me, other)).status_code == 404
    assert app_client.get("/api/v1/memory", headers=me.headers).status_code == 400  # no workspace header


def test_locked_memory_gives_a_clear_error(data_dir: Path, clock: FakeClock) -> None:
    from app.memory.crypto import KEY_SECRET_NAME

    secrets = MemorySecretStore()
    settings = make_settings(data_dir)
    with TestClient(
        create_app(settings, secret_store=secrets, clock=clock, embedder=HashEmbedder())
    ) as client:
        me = pair_device(client, "Laptop")
        ws = _workspaces(client, me)["personal"]
        _add(client, me, ws, "Факт для проверки блокировки")
        token = me.device_token
    secrets.delete(KEY_SECRET_NAME)  # the key is gone, the encrypted items stay
    with TestClient(
        create_app(settings, secret_store=secrets, clock=clock, embedder=HashEmbedder())
    ) as client:
        session = client.post("/api/v1/auth/session", json={"device_token": token, "pin": "482915"})
        me = Device(me.device_id, token, session.json()["session_token"])
        response = client.get("/api/v1/memory", headers=_h(me, ws))
        assert response.status_code == 503 and response.json()["error"]["code"] == "memory_locked"
        summary = client.get("/api/v1/memory/summary", headers=_h(me, ws)).json()
        assert summary["available"] is False and summary["locked_reason"] == "key_missing"


# ---------------------------------------------------------------- command patterns


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("Забудь про склад в Самарканде", "склад в Самарканде"),
        ("Jarvis, forget about my old address", "my old address"),
        ("Eski manzilni unut", "Eski manzil"),
        ("Unut: eski manzil", "eski manzil"),
        ("Забудь это", ""),
        ("Forget it", ""),
    ],
)
def test_forget_patterns(text: str, topic: str) -> None:
    assert commands.forget_request(text) == topic


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("Что ты помнишь обо мне?", ""),
        ("Что ты помнишь про склад?", "склад"),
        ("What do you remember about the warehouse?", "the warehouse"),
        ("Nimani eslaysan?", ""),
        ("Ombor haqida nima eslaysan?", "Ombor"),
    ],
)
def test_recall_patterns(text: str, topic: str) -> None:
    assert commands.recall_request(text) == topic


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("Это устарело", ""),
        ("That's outdated", ""),
        ("Bu eskirdi", ""),
        ("Склад в Самарканде — устарело", "Склад в Самарканде"),
    ],
)
def test_outdated_patterns(text: str, topic: str) -> None:
    assert commands.outdated_request(text) == topic


@pytest.mark.parametrize(
    "text", ["Я не помню, где ключи", "Как ты думаешь, это неправда?", "Запомни, что я люблю чай"]
)
def test_ordinary_messages_are_not_commands(text: str) -> None:
    assert commands.forget_request(text) is None
    assert commands.recall_request(text) is None
    assert commands.outdated_request(text) is None
    assert commands.is_command(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "Забудь про отчёты для Альфы.",
        "Что ты помнишь про отчёты?",
        "Это устарело",
        "Forget the Alpha reports",
    ],
)
def test_memory_commands_are_recognised_as_commands(text: str) -> None:
    assert commands.is_command(text) is True


# ---------------------------------------------------------------- chat commands


def _ask(client: TestClient, me: Device, ws: str, conversation: str, text: str) -> dict[str, Any]:
    posted = send(client, me, ws, conversation, text)
    assert posted.status_code == 202, posted.text
    return wait_reply(client, me, ws, conversation, posted.json()["assistant_message_id"])


def test_chat_forget_shows_candidates_and_deletes_nothing(
    app_client: TestClient, me: Device, ws: str, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    item = _add(app_client, me, ws, "Склад компании Бета находится в Самарканде")["item"]
    conversation = new_conversation(app_client, me, ws)
    reply = _ask(app_client, me, ws, conversation, "Забудь про склад в Самарканде")

    candidates = reply["used"]["memory_candidates"]
    assert candidates == {"action": "forget", "query": "склад в Самарканде", "ids": [item["id"]]}
    system = factory.requests("primary")[-1].system
    assert "NOTHING has been changed yet" in system
    assert len(_list(app_client, me, ws, status="active")) == 1  # the owner confirms on the card


def test_chat_outdated_without_topic_uses_the_previous_reply(
    app_client: TestClient, me: Device, ws: str
) -> None:
    setup_chat(app_client, me, with_backup=False)
    item = _add(app_client, me, ws, "Поставщик бумаги компания Гамма")["item"]
    conversation = new_conversation(app_client, me, ws)
    first = _ask(app_client, me, ws, conversation, "Кто наш поставщик бумаги?")
    assert first["used"]["memory"] == [item["id"]]
    second = _ask(app_client, me, ws, conversation, "Это устарело")
    assert second["used"]["memory_candidates"]["action"] == "outdated"
    assert second["used"]["memory_candidates"]["ids"] == [item["id"]]


def test_chat_what_do_you_remember_lists_entries(
    app_client: TestClient, me: Device, ws: str, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    _add(app_client, me, ws, "Любимый чай зелёный", kind="preference")
    conversation = new_conversation(app_client, me, ws)
    _ask(app_client, me, ws, conversation, "Что ты помнишь обо мне?")
    system = factory.requests("primary")[-1].system
    assert "what JARVIS remembers in general" in system and "] Любимый чай зелёный" in system
