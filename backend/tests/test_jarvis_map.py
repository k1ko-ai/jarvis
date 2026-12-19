"""«Карта JARVIS» (D-51, stage 2): GET /api/v1/system/map. Synthetic keys and names only."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.chat_helpers import SYNTHETIC_KEY, ScriptedFactory, add_provider, set_role
from tests.conftest import Device, FakeClock, make_settings, pair_device

TAILNET = "synthetic-box.tail0000.ts.net"
AZURE_KEY = "azure-SYNTHETIC-key-0123456789abcdef"
LOCAL_URL = "http://100.101.102.103:11434/v1"
IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


@pytest.fixture
def app_client(data_dir: Path, clock: FakeClock) -> Iterator[TestClient]:
    app = create_app(
        make_settings(data_dir, tailnet_host=TAILNET),
        secret_store=MemorySecretStore(),
        clock=clock,
        provider_factory=ScriptedFactory(),
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def me(app_client: TestClient) -> Device:
    return pair_device(app_client, "iPhone")


def get_map(client: TestClient, me: Device) -> dict[str, Any]:
    response = client.get("/api/v1/system/map", headers=me.headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


def service(data: dict[str, Any], service_id: str) -> dict[str, Any]:
    return dict(next(s for s in data["services"] if s["id"] == service_id))


def test_needs_a_signed_in_device(app_client: TestClient) -> None:
    assert app_client.get("/api/v1/system/map").status_code == 401


def test_shows_services_and_what_they_are_used_for(app_client: TestClient, me: Device) -> None:
    add_provider(app_client, me, "open-ai", monthly_budget_usd=20)
    set_role(app_client, me, "main", provider_id="open-ai", model="primary-small")
    data = get_map(app_client, me)

    openai = service(data, "provider:open-ai")
    assert openai["key_set"] is True
    assert openai["enabled"] is True
    assert "main" in openai["used_for"]
    assert {"talk", "stt"} <= set(openai["used_for"])  # the conversation and recognition use its key
    scopes = [limit["scope"] for limit in openai["limits"]]
    assert scopes == ["open-ai", "global", "talk", "voice"]
    assert openai["limits"][0]["limit_usd"] == 20
    assert openai["limits"][2]["limit_usd"] == 10.0  # the talk limit (D-32)
    assert openai["limits"][3]["limit_usd"] == 5.0  # the voice limit (D-30)

    azure = service(data, "azure")
    assert azure["key_set"] is False
    assert azure["limits"] == [data["limits"]["voice"]]
    assert data["parts"]["remote_access"] == "tailnet"
    assert data["parts"]["kill_switch"] is False
    assert data["parts"]["memory"]["encrypted"] is True


def test_limits_follow_the_settings(app_client: TestClient, me: Device) -> None:
    add_provider(app_client, me, "open-ai")
    put = app_client.put("/api/v1/voice/talk/settings", json={"monthly_limit_usd": 0.9}, headers=me.headers)
    assert put.status_code == 200, put.text
    budget = app_client.put("/api/v1/usage/budget", json={"monthly_budget_usd": 50}, headers=me.headers)
    assert budget.is_success
    data = get_map(app_client, me)
    assert data["limits"]["talk"]["limit_usd"] == 0.9
    assert data["limits"]["global_ai"]["limit_usd"] == 50
    assert data["limits"]["talk"]["state"] == "ok"


def test_never_shows_keys_addresses_or_folders(app_client: TestClient, me: Device) -> None:
    add_provider(app_client, me, "open-ai")
    add_provider(app_client, me, "local", kind="openai_compatible", base_url=LOCAL_URL)
    key = app_client.put("/api/v1/voice/key", json={"value": AZURE_KEY}, headers=me.headers)
    assert key.status_code == 204
    data = get_map(app_client, me)
    text = json.dumps(data)

    assert service(data, "azure")["key_set"] is True
    folder = json.dumps(str(app_client.app.state.settings.data_dir))[1:-1]  # type: ignore[attr-defined]
    for secret in (SYNTHETIC_KEY, AZURE_KEY, LOCAL_URL, TAILNET, "tail0000", folder):
        assert secret not in text
    assert not IP.search(text)
    assert "base_url" not in text
    assert "folder" not in text
    assert "secret_ref" not in text
