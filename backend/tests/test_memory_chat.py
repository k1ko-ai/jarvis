"""Phase 3 memory in the chat: explicit "remember", recall in the prompt, persistence across a
restart (acceptance 1), workspace isolation (acceptance 2), implicit extraction by the ``fast``
role, CG-1, secrets, the memory tools and /health. Fake providers, synthetic data only."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.llm.fake import FakeTurn
from app.llm.types import ToolCall
from app.main import create_app
from app.memory.crypto import KEY_SECRET_NAME, MemoryCipher
from app.platform.secrets import MemorySecretStore
from tests.chat_helpers import (
    ScriptedFactory,
    add_provider,
    new_conversation,
    send,
    set_role,
    setup_chat,
    wait_reply,
    wait_until,
)
from tests.conftest import Device, FakeClock, make_settings, pair_device
from tests.memory_helpers import HashEmbedder

SYNTHETIC_PASSPORT = "AA1234567"
MEMORY_BLOCK = "<memory>\n["  # the block itself, not the rule that mentions the tag


@pytest.fixture
def factory() -> ScriptedFactory:
    return ScriptedFactory()


@pytest.fixture
def secrets() -> MemorySecretStore:
    return MemorySecretStore()


_KEYS: list[MemorySecretStore] = []  # the SecretStore of the app under test, to decrypt in asserts


def _app(data_dir: Path, clock: FakeClock, factory: ScriptedFactory, secrets: MemorySecretStore) -> Any:
    _KEYS.append(secrets)
    return create_app(
        make_settings(data_dir),
        secret_store=secrets,
        clock=clock,
        provider_factory=factory,
        embedder=HashEmbedder(),
    )


@pytest.fixture
def app_client(
    data_dir: Path, clock: FakeClock, factory: ScriptedFactory, secrets: MemorySecretStore
) -> Iterator[TestClient]:
    with TestClient(_app(data_dir, clock, factory, secrets)) as client:
        yield client


@pytest.fixture
def me(app_client: TestClient) -> Device:
    return pair_device(app_client, "Laptop")


def _personal(client: TestClient, me: Device) -> str:
    items = client.get("/api/v1/workspaces", headers=me.headers).json()["items"]
    return str(next(w["id"] for w in items if w["kind"] == "personal"))


@pytest.fixture
def ws_id(app_client: TestClient, me: Device) -> str:
    return _personal(app_client, me)


def _ask(client: TestClient, me: Device, ws: str, conversation: str, text: str) -> dict[str, Any]:
    posted = send(client, me, ws, conversation, text)
    assert posted.status_code == 202, posted.text
    return wait_reply(client, me, ws, conversation, posted.json()["assistant_message_id"])


def _items(data_dir: Path) -> list[tuple[str, str, str, str]]:
    """Memory items with their text decrypted (the key is in the test's SecretStore)."""
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        rows = connection.execute(
            "SELECT id, content, status, source_type, workspace_id FROM memory_items ORDER BY created_at"
        ).fetchall()
    cipher = MemoryCipher(_KEYS[-1].get(KEY_SECRET_NAME) or "")
    return [(cipher.decrypt_text(c, i) or "", st, src, ws) for i, c, st, src, ws in rows]


def test_explicit_remember_is_saved_before_the_reply_and_recalled_later(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    conversation = new_conversation(app_client, me, ws_id)
    _ask(app_client, me, ws_id, conversation, "Запомни, что отчёты для компании Альфа я делаю в Excel")

    assert _items(data_dir) == [
        ("отчёты для компании Альфа я делаю в Excel", "active", "user_explicit", ws_id)
    ]
    first = factory.requests("primary")[0].system
    assert "<memory_notice>" in first and "saved to long-term memory" in first

    other = new_conversation(app_client, me, ws_id)
    reply = _ask(app_client, me, ws_id, other, "В каком формате делать отчёты для Альфы?")
    system = factory.requests("primary")[-1].system
    assert MEMORY_BLOCK in system and "] отчёты для компании Альфа я делаю в Excel" in system
    assert "user_explicit, conf 1.0]" in system
    assert len(reply["used"]["memory"]) == 1


def test_memory_survives_a_restart(
    data_dir: Path, clock: FakeClock, factory: ScriptedFactory, secrets: MemorySecretStore
) -> None:
    """Acceptance 1: a fact told in one session is used in a new session after a restart."""
    with TestClient(_app(data_dir, clock, factory, secrets)) as client:
        me = pair_device(client, "Laptop")
        ws = _personal(client, me)
        setup_chat(client, me, with_backup=False)
        _ask(client, me, ws, new_conversation(client, me, ws), "Запомни: мой любимый цвет синий")
        token = me.device_token

    restarted = ScriptedFactory()
    with TestClient(_app(data_dir, clock, restarted, secrets)) as client:
        session = client.post("/api/v1/auth/session", json={"device_token": token, "pin": "482915"})
        me = Device(me.device_id, token, session.json()["session_token"])
        ws = _personal(client, me)
        _ask(client, me, ws, new_conversation(client, me, ws), "Какой мой любимый цвет?")
        assert "] мой любимый цвет синий" in restarted.requests("primary")[-1].system


def test_memory_never_crosses_workspaces(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    """Acceptance 2: a fact from workspace A is not used in workspace B."""
    setup_chat(app_client, me, with_backup=False)
    _ask(app_client, me, ws_id, new_conversation(app_client, me, ws_id), "Запомни: склад компании в Ташкенте")
    company = app_client.post("/api/v1/workspaces", json={"name": "Company"}, headers=me.headers).json()["id"]
    reply = _ask(app_client, me, company, new_conversation(app_client, me, company), "Где склад компании?")
    assert MEMORY_BLOCK not in factory.requests("primary")[-1].system
    assert reply["used"]["memory"] == []


def test_a_secret_is_not_saved_and_the_reply_is_told(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    conversation = new_conversation(app_client, me, ws_id)
    _ask(app_client, me, ws_id, conversation, "Запомни мой пароль: password=Synthetic-Pass-9931")
    assert _items(data_dir) == []
    system = factory.requests("primary")[0].system
    assert "NOT saved: it looks like a secret" in system and "Synthetic-Pass-9931" not in system


def test_implicit_facts_come_from_the_fast_role(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    add_provider(app_client, me, "mini")
    set_role(app_client, me, "fast", provider_id="mini", model="mini-small")
    extracted = [
        {
            "content": "Владелец ведёт бухгалтерию в 1С",
            "kind": "fact",
            "category": "business",
            "subject": "accounting software",
            "confidence": 0.9,
            "importance": 3,
        },
        {"content": "Возможно, владелец сменит 1С", "kind": "assumption", "confidence": 0.5},
    ]
    factory.scripts["mini"].append(FakeTurn(text=json.dumps(extracted, ensure_ascii=False)))
    _ask(
        app_client,
        me,
        ws_id,
        new_conversation(app_client, me, ws_id),
        "Бухгалтерию я веду в 1С, подумываю сменить",
    )
    wait_until(lambda: len(_items(data_dir)) == 2)
    assert {(c, s, src) for c, s, src, _ in _items(data_dir)} == {
        ("Владелец ведёт бухгалтерию в 1С", "active", "user_implicit"),
        ("Возможно, владелец сменит 1С", "pending_review", "user_implicit"),
    }
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        roles = connection.execute("SELECT role FROM llm_usage WHERE provider_id = 'mini'").fetchall()
    assert roles == [("fast",)]


def test_memory_commands_are_never_mined_for_new_memory(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory, data_dir: Path
) -> None:
    """R3-9 finding: "Забудь про …" was stored by the fast role as a new "decision"."""
    setup_chat(app_client, me, with_backup=False)
    add_provider(app_client, me, "mini")
    set_role(app_client, me, "fast", provider_id="mini", model="mini-small")
    # Whoever asks the fast model first gets this answer: only the last, ordinary message may.
    extracted = [{"content": "Владелец ведёт бухгалтерию в 1С", "kind": "fact", "confidence": 0.9}]
    factory.scripts["mini"].append(FakeTurn(text=json.dumps(extracted, ensure_ascii=False)))
    conversation = new_conversation(app_client, me, ws_id)
    _ask(app_client, me, ws_id, conversation, "Запомни, что отчёты для Альфы я делаю в Excel")
    for command in (
        "Забудь про отчёты для Альфы",
        "Что ты помнишь про отчёты?",
        "Это устарело",
        "Unut Alfa hisobotlarini",
        "Forget the Alpha reports",
    ):
        _ask(app_client, me, ws_id, conversation, command)
    _ask(app_client, me, ws_id, conversation, "Бухгалтерию я веду в 1С")
    wait_until(lambda: len(_items(data_dir)) == 2)

    assert [(c, src) for c, _, src, _ in _items(data_dir)] == [
        ("отчёты для Альфы я делаю в Excel", "user_explicit"),
        ("Владелец ведёт бухгалтерию в 1С", "user_implicit"),
    ]
    asked = [r.messages[-1].content for r in factory.requests("mini")]
    assert len(asked) == 1 and "Бухгалтерию я веду в 1С" in str(asked[0])


def test_a_new_explicit_entry_is_not_reported_as_already_saved(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory
) -> None:
    """R3-3 finding: the reply said "Это уже сохранено" for an entry written by this message."""
    setup_chat(app_client, me, with_backup=False)
    _ask(app_client, me, ws_id, new_conversation(app_client, me, ws_id), "Запомни: офис открывается в 9")
    system = factory.requests("primary")[0].system
    assert "saved to long-term memory just now" in system
    assert "do not say it was already saved" in system


def test_later_turns_see_what_the_memory_system_did(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory, data_dir: Path
) -> None:
    """F-3: one turn later the model took back a true "the system rejected it" / "saved". The outcome
    of an explicit "remember" is kept on the message and shown in the history of later turns."""
    setup_chat(app_client, me, with_backup=False)
    conversation = new_conversation(app_client, me, ws_id)
    _ask(app_client, me, ws_id, conversation, "Запомни: пароль от почты: Synthetic-Pass-9931")
    _ask(app_client, me, ws_id, conversation, "Eslab qol: ofis internetini NetTest beradi")
    _ask(app_client, me, ws_id, conversation, "Ты правда это сохранил?")

    request = factory.requests("primary")[-1]
    owner_turns = [str(m.content) for m in request.messages if m.role == "user"]
    assert owner_turns[0].endswith(
        "[memory system: this request to remember was handled before the reply: NOT saved: the system "
        "rejected it as a secret (password, key or card number)]"
    )
    assert owner_turns[1].endswith(
        "[memory system: this request to remember was handled before the reply: saved to long-term memory]"
    )
    assert "[memory system" not in owner_turns[2]  # the current turn has its notice in the prompt
    assert "never take back what an earlier reply said" in request.system
    assert [c for c, *_ in _items(data_dir)] == ["ofis internetini NetTest beradi"]


def test_casual_message_without_fast_role_calls_no_extra_model(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    _ask(app_client, me, ws_id, new_conversation(app_client, me, ws_id), "Как дела? Сегодня я немного устал")
    assert len(factory.requests("primary")) == 1
    assert _items(data_dir) == []


def test_cg1_messages_are_never_mined_for_memory(
    app_client: TestClient, me: Device, factory: ScriptedFactory, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    add_provider(app_client, me, "mini")
    set_role(app_client, me, "fast", provider_id="mini", model="mini-small")
    pii = app_client.post(
        "/api/v1/workspaces", json={"name": "Clients", "contains_client_pii": True}, headers=me.headers
    ).json()["id"]
    app_client.put(
        f"/api/v1/workspaces/{pii}/providers", json={"provider_ids": ["primary", "mini"]}, headers=me.headers
    )
    conversation = new_conversation(app_client, me, pii)
    _ask(app_client, me, pii, conversation, f"Запомни: паспорт клиента Иванова {SYNTHETIC_PASSPORT}")
    _ask(app_client, me, pii, conversation, f"Клиент Петров, паспорт {SYNTHETIC_PASSPORT}, просит отсрочку")
    assert _items(data_dir) == []
    assert factory.requests("mini") == []
    assert "client identifiers" in factory.requests("primary")[0].system


def test_memory_tools_search_and_propose(
    app_client: TestClient, me: Device, ws_id: str, factory: ScriptedFactory, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    conversation = new_conversation(app_client, me, ws_id)
    _ask(app_client, me, ws_id, conversation, "Запомни: встреча с бухгалтером по вторникам")
    factory.scripts["primary"] += [
        FakeTurn(tool_calls=[ToolCall("c1", "memory.search", {"query": "бухгалтер встреча"})]),
        FakeTurn(
            tool_calls=[
                ToolCall("c2", "memory.propose", {"content": "Владелец предпочитает утренние встречи"})
            ]
        ),
        FakeTurn(text="Готово"),
    ]
    _ask(app_client, me, ws_id, conversation, "Когда у меня встречи?")
    tool_results = [m for m in factory.requests("primary")[-1].messages if m.role == "tool"]
    found = json.loads(tool_results[0].tool_result.content)  # type: ignore[union-attr]
    assert [i["content"] for i in found["items"]] == ["встреча с бухгалтером по вторникам"]
    proposed = json.loads(tool_results[1].tool_result.content)  # type: ignore[union-attr]
    assert proposed["saved"] is True and proposed["status"] == "pending_review"
    assert ("Владелец предпочитает утренние встречи", "pending_review", "user_implicit", ws_id) in _items(
        data_dir
    )


def test_health_names_the_vector_store_and_model(app_client: TestClient) -> None:
    memory = app_client.get("/api/v1/health").json()["memory"]
    assert memory["available"] is True and memory["encrypted"] is True
    assert memory["vector_store"] == "numpy-encrypted"
    assert memory["embedding_model"] == HashEmbedder.name and memory["embedder"] == "ready"


def test_memory_key_cannot_be_changed_through_the_secrets_api(
    app_client: TestClient, me: Device, secrets: MemorySecretStore
) -> None:
    key = secrets.get("memory.key")
    assert key  # created at start-up for the empty memory
    for name in ("memory.key", "backup.password"):
        put = app_client.put(f"/api/v1/secrets/{name}", json={"value": "x" * 44}, headers=me.headers)
        assert (put.status_code, put.json()["error"]["code"]) == (409, "reserved_secret")
        assert app_client.delete(f"/api/v1/secrets/{name}", headers=me.headers).status_code == 409
    assert secrets.get("memory.key") == key


def test_memory_items_are_stored_encrypted(
    app_client: TestClient, me: Device, ws_id: str, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    _ask(app_client, me, ws_id, new_conversation(app_client, me, ws_id), "Запомни: дочь зовут Малика")
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        stored = connection.execute("SELECT content FROM memory_items").fetchall()
        tokens = connection.execute("SELECT tokens FROM memory_fts").fetchall()
    assert len(stored) == 1 and stored[0][0].startswith("v1:") and "Малика" not in stored[0][0]
    assert "малика" not in tokens[0][0].lower()


def test_no_implicit_extraction_in_a_client_data_workspace(
    app_client: TestClient, me: Device, factory: ScriptedFactory, data_dir: Path
) -> None:
    setup_chat(app_client, me, with_backup=False)
    add_provider(app_client, me, "mini")
    set_role(app_client, me, "fast", provider_id="mini", model="mini-small")
    pii = app_client.post(
        "/api/v1/workspaces", json={"name": "Clients", "contains_client_pii": True}, headers=me.headers
    ).json()["id"]
    app_client.put(
        f"/api/v1/workspaces/{pii}/providers", json={"provider_ids": ["primary", "mini"]}, headers=me.headers
    )
    _ask(
        app_client,
        me,
        pii,
        new_conversation(app_client, me, pii),
        "Клиент Петров предпочитает звонки после обеда",
    )
    assert factory.requests("mini") == []
    assert _items(data_dir) == []


def test_memory_written_event_reaches_the_ui(app_client: TestClient, me: Device, ws_id: str) -> None:
    setup_chat(app_client, me, with_backup=False)
    conversation = new_conversation(app_client, me, ws_id)
    with app_client.websocket_connect("/api/v1/ws") as ws:
        ws.send_json({"type": "auth", "token": me.session_token})
        ws.receive_json()
        send(app_client, me, ws_id, conversation, "Запомни: офис на третьем этаже")
        while True:
            event = ws.receive_json()
            if event["type"] == "memory.written":
                break
    assert event["item"]["content"] == "офис на третьем этаже" and event["item"]["status"] == "active"
