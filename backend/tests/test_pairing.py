"""Phase 3M part 1: "Add device" pairing codes, the tailnet address and live sync between devices."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.llm.fake import FakeTurn
from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.chat_helpers import ScriptedFactory, new_conversation, send, setup_chat, wait_reply
from tests.conftest import TEST_PIN, Device, FakeClock, make_settings, pair_device, ws_headers

TAILNET = "zenbook.tail1234.ts.net"


def _start(client: TestClient, me: Device, pin: str = TEST_PIN) -> Any:
    return client.post("/api/v1/devices/pairing", json={"pin": pin}, headers=me.headers)


def _bootstrap(client: TestClient, code: str, name: str = "iPhone") -> Any:
    return client.post("/api/v1/auth/bootstrap", json={"code": code, "device_name": name})


# ---------------------------------------------------------------- pairing codes


def test_a_pairing_code_pairs_one_device_once(client: TestClient, owner: Device) -> None:
    started = _start(client, owner)
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["expires_in_s"] == 300
    assert body["url"].endswith(f"/#pair={body['code']}")

    first = _bootstrap(client, body["code"])
    assert first.status_code == 201
    session = client.post(
        "/api/v1/auth/session", json={"device_token": first.json()["device_token"], "pin": TEST_PIN}
    )
    assert session.status_code == 200
    assert _bootstrap(client, body["code"]).status_code == 401  # acceptance 5: single use

    names = [d["name"] for d in client.get("/api/v1/devices", headers=owner.headers).json()["items"]]
    assert names == ["Laptop", "iPhone"]


def test_a_pairing_code_expires_after_five_minutes(
    client: TestClient, owner: Device, clock: FakeClock
) -> None:
    code = _start(client, owner).json()["code"]
    clock.advance(301)
    assert _bootstrap(client, code).status_code == 401  # acceptance 5: not after 5 min


def test_a_new_pairing_code_cancels_the_previous_one(client: TestClient, owner: Device) -> None:
    old = _start(client, owner).json()["code"]
    new = _start(client, owner).json()["code"]
    assert _bootstrap(client, old).status_code == 401
    assert _bootstrap(client, new).status_code == 201


def test_closing_the_dialog_cancels_the_code(client: TestClient, owner: Device) -> None:
    code = _start(client, owner).json()["code"]
    assert client.delete("/api/v1/devices/pairing", headers=owner.headers).status_code == 204
    assert _bootstrap(client, code).status_code == 401


def test_pairing_needs_the_pin_and_a_session(client: TestClient, owner: Device) -> None:
    wrong = _start(client, owner, pin="000000")
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "invalid_pin"
    assert client.post("/api/v1/devices/pairing", json={"pin": TEST_PIN}).status_code == 401


def test_a_pairing_code_is_never_stored_or_logged(client: TestClient, owner: Device, data_dir: Path) -> None:
    code = _start(client, owner).json()["code"]
    _bootstrap(client, code)
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        dump = "\n".join(connection.iterdump())
    assert code not in dump
    assert "device.pairing" in dump and '"via": "pairing"' in dump
    log = (data_dir / "logs" / "jarvis.log").read_text(encoding="utf-8")
    assert code not in log


def test_launch_links_keep_working_next_to_pairing(client: TestClient, owner: Device) -> None:
    _start(client, owner)
    phone = pair_device(client, "Phone")  # pair_device uses a launch code
    assert client.get("/api/v1/settings", headers=phone.headers).status_code == 200


# ---------------------------------------------------------------- tailnet address


@pytest.fixture
def tailnet_client(data_dir: Path, clock: FakeClock) -> Iterator[TestClient]:
    settings = make_settings(data_dir, tailnet_host=TAILNET)
    with TestClient(create_app(settings, secret_store=MemorySecretStore(), clock=clock)) as test_client:
        yield test_client


def test_the_tailnet_address_is_allowed_only_when_configured(
    client: TestClient, tailnet_client: TestClient
) -> None:
    phone = {"Host": TAILNET, "Origin": f"https://{TAILNET}"}
    assert client.get("/api/v1/health", headers=phone).status_code == 403
    health = tailnet_client.get("/api/v1/health", headers=phone)
    assert health.status_code == 200
    assert health.json()["remote_access"] == "tailnet"
    assert client.get("/api/v1/health").json()["remote_access"] == "off"
    other = {"Host": "evil.tail1234.ts.net", "Origin": "https://evil.tail1234.ts.net"}
    assert tailnet_client.get("/api/v1/health", headers=other).status_code == 403
    plain_http = {"Host": TAILNET, "Origin": f"http://{TAILNET}"}
    assert tailnet_client.get("/api/v1/health", headers=plain_http).status_code == 403


def test_the_pairing_link_points_to_the_tailnet_address(tailnet_client: TestClient) -> None:
    owner = pair_device(tailnet_client, "Laptop")
    body = _start(tailnet_client, owner).json()
    assert body["url"] == f"https://{TAILNET}/#pair={body['code']}"
    assert body["remote_access"] == "tailnet"


@pytest.mark.parametrize(
    "value",
    [
        "https://zenbook.tail1234.ts.net",
        "zenbook.tail1234.ts.net:443",
        "zenbook.tail1234.ts.net/path",
        "example.com",
        "0.0.0.0",
        "*.ts.net",
        "-bad.ts.net",
    ],
)
def test_only_a_tailnet_name_is_accepted(data_dir: Path, value: str) -> None:
    with pytest.raises(ValidationError):
        make_settings(data_dir, tailnet_host=value)


def test_the_tailnet_name_is_normalised(data_dir: Path) -> None:
    settings: Settings = make_settings(data_dir, tailnet_host="  ZenBook.Tail1234.TS.net.  ")
    assert settings.tailnet_host == TAILNET
    assert f"https://{TAILNET}" in settings.effective_allowed_origins()
    assert make_settings(data_dir, tailnet_host="").tailnet_host is None


def test_phone_access_never_opens_the_backend_beyond_loopback(data_dir: Path) -> None:
    settings = make_settings(data_dir, tailnet_host=TAILNET)
    assert settings.host == "127.0.0.1"  # tailscale serve is the only way in (SECURITY_ARCHITECTURE §2a)


# ---------------------------------------------------------------- live sync between devices


def test_a_message_from_the_phone_reaches_the_laptop_live(data_dir: Path, clock: FakeClock) -> None:
    """Acceptance 1 (server side): the laptop's open socket hears the phone's conversation."""
    factory = ScriptedFactory()
    app = create_app(
        make_settings(data_dir), secret_store=MemorySecretStore(), clock=clock, provider_factory=factory
    )
    with TestClient(app) as client:
        laptop = pair_device(client, "Laptop")
        phone = pair_device(client, "iPhone")
        ws_id = next(
            w["id"]
            for w in client.get("/api/v1/workspaces", headers=laptop.headers).json()["items"]
            if w["kind"] == "personal"
        )
        setup_chat(client, laptop, with_backup=False)
        factory.scripts["primary"].append(FakeTurn(text="Привет с ноутбука"))
        with client.websocket_connect("/api/v1/ws") as socket:
            socket.send_json({"type": "auth", "token": laptop.session_token})
            assert socket.receive_json()["type"] == "auth.ok"
            conversation = new_conversation(client, phone, ws_id)
            posted = send(client, phone, ws_id, conversation, "Сообщение с телефона").json()
            seen: list[str] = []
            while "chat.done" not in seen:
                event = socket.receive_json()
                if event.get("conversation_id") == conversation:
                    seen.append(str(event["type"]))
        reply = wait_reply(client, phone, ws_id, conversation, posted["assistant_message_id"])
        assert reply["content"] == "Привет с ноутбука"
        listed = client.get(
            f"/api/v1/conversations/{conversation}/messages", headers=ws_headers(laptop, ws_id)
        )
        assert [m["content"] for m in listed.json()["items"]][:1] == ["Сообщение с телефона"]
