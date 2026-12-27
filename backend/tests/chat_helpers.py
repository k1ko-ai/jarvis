"""Shared setup for chat integration tests: a scripted provider factory and helpers."""

from __future__ import annotations

import time
from typing import Any

from fastapi.testclient import TestClient
from ulid import ULID

from app.llm.fake import FakeLLMProvider, FakeTurn
from tests.conftest import Device, ws_headers

SYNTHETIC_KEY = "sk-SYNTHETIC-chat-key-a1b2c3d4e5f6a7b8"


class ScriptedFactory:
    """One FakeLLMProvider per provider id; tests append FakeTurns to ``scripts[id]``."""

    def __init__(self) -> None:
        self.scripts: dict[str, list[FakeTurn]] = {}
        self.instances: dict[str, FakeLLMProvider] = {}

    def __call__(self, *, kind: str, provider_id: str, api_key: str | None, **_: Any) -> FakeLLMProvider:
        script = self.scripts.setdefault(provider_id, [])
        fake = FakeLLMProvider(
            provider_id, script=script, models=(f"{provider_id}-small", f"{provider_id}-large")
        )
        self.instances[provider_id] = fake
        return fake

    def requests(self, provider_id: str) -> list[Any]:
        fake = self.instances.get(provider_id)
        return fake.requests if fake else []


def add_provider(client: TestClient, me: Device, provider_id: str, **extra: Any) -> None:
    body = {
        "id": provider_id,
        "kind": "openai",
        "display_name": provider_id.title(),
        "api_key": SYNTHETIC_KEY,
    }
    body.update(extra)
    created = client.post("/api/v1/providers", json=body, headers=me.headers)
    assert created.status_code == 201, created.text
    assert client.post(f"/api/v1/providers/{provider_id}/test", headers=me.headers).json()["ok"]


def set_role(client: TestClient, me: Device, role: str = "main", **values: Any) -> None:
    response = client.put("/api/v1/model-roles", json={role: values}, headers=me.headers)
    assert response.status_code == 200, response.text


def setup_chat(
    client: TestClient, me: Device, fallback_policy: str = "ask", with_backup: bool = True
) -> None:
    add_provider(client, me, "primary")
    role: dict[str, Any] = {
        "provider_id": "primary",
        "model": "primary-small",
        "fallback_policy": fallback_policy,
    }
    if with_backup:
        add_provider(client, me, "backup", kind="anthropic")
        role.update({"fallback_provider_id": "backup", "fallback_model": "backup-small"})
    set_role(client, me, **role)
    # replies in a workspace marked «Ответы клиентам» use the role client (D-79), no fallback
    set_role(client, me, "client", provider_id="primary", model="primary-small", fallback_policy="never")


def new_conversation(client: TestClient, me: Device, workspace_id: str) -> str:
    response = client.post("/api/v1/conversations", json={}, headers=ws_headers(me, workspace_id))
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def send(
    client: TestClient, me: Device, workspace_id: str, conversation_id: str, text: str, **extra: Any
) -> Any:
    body = {"client_msg_id": str(ULID()), "content": text, **extra}
    return client.post(
        f"/api/v1/conversations/{conversation_id}/messages", json=body, headers=ws_headers(me, workspace_id)
    )


def messages(client: TestClient, me: Device, workspace_id: str, conversation_id: str) -> list[dict[str, Any]]:
    response = client.get(
        f"/api/v1/conversations/{conversation_id}/messages", headers=ws_headers(me, workspace_id)
    )
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def wait_reply(
    client: TestClient,
    me: Device,
    workspace_id: str,
    conversation_id: str,
    message_id: str,
    timeout: float = 5.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for item in messages(client, me, workspace_id, conversation_id):
            if item["id"] == message_id and item["status"] != "streaming":
                return item
        time.sleep(0.02)
    raise AssertionError("the reply did not finish in time")


def wait_until(predicate: Any, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition not reached in time")


def wait_follow_up_done(client: TestClient, timeout: float = 10.0) -> None:
    """Wait until every chat run has finished its follow-up work too.

    ``wait_reply`` returns once the reply is saved, but the run then still looks for something
    to remember in the owner's message (memory extraction, role ``fast``). A test that sets the
    ``fast`` role right after the chat must wait for that first, or a late extraction can use it.
    """
    runs = client.app.state.runtime.runs  # type: ignore[attr-defined]
    wait_until(lambda: not runs._runs, timeout)
