"""Phase 3M part 2: what the phone may cache, and tasks made offline arrive exactly once."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db.engine import downgrade_database, upgrade_database
from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.chat_helpers import ScriptedFactory, new_conversation, send, setup_chat, wait_reply
from tests.conftest import Device, FakeClock, make_settings, pair_device, ws_headers

CLIENT_SECRET_NAME = "Клиент Синтетик ООО"  # synthetic; must never reach the phone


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


def _new_task(client: TestClient, me: Device, ws: str, **body: Any) -> Any:
    return client.post("/api/v1/tasks", json={"title": "Купить хлеб", **body}, headers=ws_headers(me, ws))


# ---------------------------------------------------------------- client_task_id


def test_a_repeated_offline_task_is_created_once(app_client: TestClient, me: Device, ws_id: str) -> None:
    first = _new_task(app_client, me, ws_id, client_task_id="01JOFFLINETASK0000000001")
    again = _new_task(app_client, me, ws_id, client_task_id="01JOFFLINETASK0000000001")
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    assert first.json()["client_task_id"] == "01JOFFLINETASK0000000001"
    tasks = app_client.get("/api/v1/tasks", headers=ws_headers(me, ws_id)).json()["items"]
    assert [t["title"] for t in tasks] == ["Купить хлеб"]


def test_tasks_without_a_client_id_are_never_merged(app_client: TestClient, me: Device, ws_id: str) -> None:
    assert _new_task(app_client, me, ws_id).status_code == 201
    assert _new_task(app_client, me, ws_id).status_code == 201
    assert len(app_client.get("/api/v1/tasks", headers=ws_headers(me, ws_id)).json()["items"]) == 2


def test_the_same_client_id_in_another_workspace_is_another_task(
    app_client: TestClient, me: Device, ws_id: str
) -> None:
    other = app_client.post("/api/v1/workspaces", json={"name": "Work"}, headers=me.headers).json()["id"]
    a = _new_task(app_client, me, ws_id, client_task_id="01JOFFLINETASK0000000002")
    b = _new_task(app_client, me, other, client_task_id="01JOFFLINETASK0000000002")
    assert (a.status_code, b.status_code) == (201, 201) and a.json()["id"] != b.json()["id"]


@pytest.mark.parametrize("bad", ["short", "has spaces in it!", "x" * 41])
def test_a_malformed_client_task_id_is_refused(
    app_client: TestClient, me: Device, ws_id: str, bad: str
) -> None:
    assert _new_task(app_client, me, ws_id, client_task_id=bad).status_code == 422


def test_migration_0004_goes_down_and_up(tmp_path: Path) -> None:
    db = tmp_path / "jarvis.db"
    upgrade_database(db)
    downgrade_database(db, "0003_phase3_memory")
    with sqlite3.connect(db) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(tasks)")}
    connection.close()
    assert "client_task_id" not in columns
    upgrade_database(db)
    with sqlite3.connect(db) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(tasks)")}
    connection.close()
    assert "client_task_id" in columns


# ---------------------------------------------------------------- snapshot


def test_the_snapshot_needs_a_signed_in_device(app_client: TestClient) -> None:
    assert app_client.get("/api/v1/offline/snapshot").status_code == 401


def test_the_snapshot_never_holds_a_client_data_workspace(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    pii = app_client.post(
        "/api/v1/workspaces",
        json={"name": CLIENT_SECRET_NAME, "contains_client_pii": True},
        headers=me.headers,
    ).json()["id"]
    app_client.put(
        f"/api/v1/workspaces/{pii}/providers", json={"provider_ids": ["primary"]}, headers=me.headers
    )
    _new_task(app_client, me, pii, title="Договор с клиентом Синтетик")
    app_client.post(
        "/api/v1/memory", json={"content": "Клиент Синтетик платит в срок"}, headers=ws_headers(me, pii)
    )
    hidden = new_conversation(app_client, me, pii)
    sent = send(app_client, me, pii, hidden, "Письмо клиенту Синтетик")
    wait_reply(app_client, me, pii, hidden, sent.json()["assistant_message_id"])

    _new_task(app_client, me, ws_id, title="Купить зелёный чай")
    app_client.post("/api/v1/memory", json={"content": "Любимый чай зелёный"}, headers=ws_headers(me, ws_id))
    shown = new_conversation(app_client, me, ws_id)
    sent = send(app_client, me, ws_id, shown, "Привет с телефона")
    wait_reply(app_client, me, ws_id, shown, sent.json()["assistant_message_id"])

    response = app_client.get("/api/v1/offline/snapshot", headers=me.headers)
    assert response.status_code == 200
    text = json.dumps(response.json(), ensure_ascii=False)
    assert "Синтетик" not in text and pii not in text  # not even the name or the id

    (personal,) = response.json()["workspaces"]
    assert personal["id"] == ws_id
    assert [t["title"] for t in personal["tasks"]] == ["Купить зелёный чай"]
    assert [m["content"] for m in personal["memory"]] == ["Любимый чай зелёный"]
    (conversation,) = personal["conversations"]
    assert [m["role"] for m in conversation["messages"]] == ["user", "assistant"]
    assert conversation["messages"][0]["content"] == "Привет с телефона"
    assert conversation["messages"][0]["client_msg_id"]  # the outbox matches its sent messages
    assert set(conversation["messages"][0]) == {
        "id",
        "client_msg_id",
        "role",
        "content",
        "status",
        "created_at",
    }


def test_the_snapshot_keeps_the_last_20_conversations(app_client: TestClient, me: Device, ws_id: str) -> None:
    for _ in range(22):
        new_conversation(app_client, me, ws_id)
    (personal,) = app_client.get("/api/v1/offline/snapshot", headers=me.headers).json()["workspaces"]
    assert len(personal["conversations"]) == 20


def test_locked_memory_is_left_out_not_an_error(app_client: TestClient, me: Device, ws_id: str) -> None:
    app_client.app.state.runtime.memory.lock_reason = "key_missing"  # type: ignore[attr-defined]
    app_client.app.state.runtime.memory.cipher = None  # type: ignore[attr-defined]
    response = app_client.get("/api/v1/offline/snapshot", headers=me.headers)
    assert response.status_code == 200
    assert response.json()["workspaces"][0]["memory"] is None
