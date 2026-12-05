import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.conftest import TEST_PIN, Device, FakeClock, pair_device


def _launch_code(client: TestClient) -> str:
    return client.app.state.runtime.launch_codes.issue()  # type: ignore[attr-defined,no-any-return]


def test_launch_code_works_once(client: TestClient) -> None:
    code = _launch_code(client)
    first = client.post("/api/v1/auth/bootstrap", json={"code": code, "device_name": "Laptop"})
    second = client.post("/api/v1/auth/bootstrap", json={"code": code, "device_name": "Other"})

    assert first.status_code == 201
    assert second.status_code == 401
    assert second.json()["error"]["code"] == "invalid_launch_code"


def test_launch_code_expires_after_five_minutes(client: TestClient, clock: FakeClock) -> None:
    code = _launch_code(client)
    clock.advance(5 * 60 + 1)

    response = client.post("/api/v1/auth/bootstrap", json={"code": code})

    assert response.status_code == 401


def test_launch_code_valid_just_before_expiry(client: TestClient, clock: FakeClock) -> None:
    code = _launch_code(client)
    clock.advance(5 * 60 - 5)
    assert client.post("/api/v1/auth/bootstrap", json={"code": code}).status_code == 201


def test_device_token_is_stored_only_as_hash(client: TestClient, owner: Device) -> None:
    import sqlite3

    db_path = client.app.state.database_path  # type: ignore[attr-defined]
    with sqlite3.connect(db_path) as connection:
        dump = "\n".join(connection.iterdump())
    assert owner.device_token not in dump
    assert owner.session_token not in dump


def test_pin_must_be_set_before_use(client: TestClient) -> None:
    device = pair_device(client, pin=None)
    response = client.get("/api/v1/workspaces", headers=device.headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "pin_required"
    assert client.get("/api/v1/auth/me", headers=device.headers).json()["pin_set"] is False


def test_session_requires_pin_once_set(client: TestClient, owner: Device) -> None:
    no_pin = client.post("/api/v1/auth/session", json={"device_token": owner.device_token})
    wrong = client.post("/api/v1/auth/session", json={"device_token": owner.device_token, "pin": "000000"})
    right = client.post("/api/v1/auth/session", json={"device_token": owner.device_token, "pin": TEST_PIN})

    assert no_pin.json()["error"]["code"] == "pin_required"
    assert wrong.json()["error"]["code"] == "invalid_pin"
    assert right.status_code == 200


def test_pin_is_stored_as_argon2id(client: TestClient, owner: Device) -> None:
    import sqlite3

    with sqlite3.connect(client.app.state.database_path) as connection:  # type: ignore[attr-defined]
        pin_hash = connection.execute("SELECT pin_hash FROM app_user").fetchone()[0]
    assert pin_hash.startswith("$argon2id$")


def test_wrong_pin_attempts_are_throttled(client: TestClient, owner: Device, clock: FakeClock) -> None:
    for _ in range(5):
        client.post("/api/v1/auth/session", json={"device_token": owner.device_token, "pin": "111111"})
    blocked = client.post("/api/v1/auth/session", json={"device_token": owner.device_token, "pin": TEST_PIN})
    assert blocked.status_code == 429

    clock.advance(61)
    assert (
        client.post(
            "/api/v1/auth/session", json={"device_token": owner.device_token, "pin": TEST_PIN}
        ).status_code
        == 200
    )


def test_pin_change_requires_old_pin(client: TestClient, owner: Device) -> None:
    missing = client.post("/api/v1/auth/pin", json={"new_pin": "1234"}, headers=owner.headers)
    ok = client.post("/api/v1/auth/pin", json={"old_pin": TEST_PIN, "new_pin": "1234"}, headers=owner.headers)

    assert missing.status_code == 401
    assert ok.status_code == 200


@pytest.mark.parametrize("pin", ["12", "abcd", "1234567890123"])
def test_pin_format_is_validated(client: TestClient, pin: str) -> None:
    device = pair_device(client, pin=None)
    assert client.post("/api/v1/auth/pin", json={"new_pin": pin}, headers=device.headers).status_code == 422


def test_session_auto_locks_after_idle(client: TestClient, owner: Device, clock: FakeClock) -> None:
    clock.advance(15 * 60 + 1)

    locked = client.get("/api/v1/settings", headers=owner.headers)
    assert locked.status_code == 423
    assert locked.json()["error"]["code"] == "locked"

    wrong = client.post("/api/v1/auth/unlock", json={"pin": "999999"}, headers=owner.headers)
    assert wrong.status_code == 401
    assert client.get("/api/v1/settings", headers=owner.headers).status_code == 423

    assert (
        client.post("/api/v1/auth/unlock", json={"pin": TEST_PIN}, headers=owner.headers).status_code == 200
    )
    assert client.get("/api/v1/settings", headers=owner.headers).status_code == 200


def test_activity_keeps_session_unlocked(client: TestClient, owner: Device, clock: FakeClock) -> None:
    for _ in range(4):
        clock.advance(10 * 60)
        assert client.get("/api/v1/settings", headers=owner.headers).status_code == 200


def test_manual_lock(client: TestClient, owner: Device) -> None:
    assert client.post("/api/v1/auth/lock", headers=owner.headers).status_code == 200
    assert client.get("/api/v1/settings", headers=owner.headers).status_code == 423


def test_session_expires_after_ttl(client: TestClient, owner: Device, clock: FakeClock) -> None:
    for _ in range(13):  # keep it active, but past the 12 h lifetime
        clock.advance(60 * 60)
        client.post("/api/v1/auth/unlock", json={"pin": TEST_PIN}, headers=owner.headers)
    assert client.get("/api/v1/settings", headers=owner.headers).status_code == 401


def test_revoked_device_gets_401_immediately(client: TestClient, owner: Device) -> None:
    phone = pair_device(client, "Phone")
    assert client.get("/api/v1/settings", headers=phone.headers).status_code == 200

    started = time.monotonic()
    revoke = client.post(f"/api/v1/devices/{phone.device_id}/revoke", headers=owner.headers)
    after = client.get("/api/v1/settings", headers=phone.headers)
    elapsed = time.monotonic() - started

    assert revoke.status_code == 200
    assert after.status_code == 401
    assert elapsed < 1.0
    again = client.post("/api/v1/auth/session", json={"device_token": phone.device_token, "pin": TEST_PIN})
    assert again.status_code == 401


def test_revoke_closes_open_websocket_within_one_second(client: TestClient, owner: Device) -> None:
    phone = pair_device(client, "Phone")
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.send_json({"type": "auth", "token": phone.session_token})
        assert ws.receive_json()["type"] == "auth.ok"

        started = time.monotonic()
        client.post(f"/api/v1/devices/{phone.device_id}/revoke", headers=owner.headers)
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert time.monotonic() - started < 1.0
        assert closed.value.code == 4401


def test_websocket_requires_auth_as_first_message(client: TestClient, owner: Device) -> None:
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401

    with client.websocket_connect(f"/api/v1/ws?token={owner.session_token}") as ws:
        ws.send_json({"type": "subscribe"})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_websocket_ping(client: TestClient, owner: Device) -> None:
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.send_json({"type": "auth", "token": owner.session_token})
        ws.receive_json()
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_devices_list_and_rename(client: TestClient, owner: Device) -> None:
    pair_device(client, "Phone")
    items = client.get("/api/v1/devices", headers=owner.headers).json()["items"]
    assert [d["name"] for d in items] == ["Laptop", "Phone"]
    assert [d["current"] for d in items] == [True, False]

    renamed = client.patch(
        f"/api/v1/devices/{owner.device_id}", json={"name": "Zenbook"}, headers=owner.headers
    )
    assert renamed.json()["name"] == "Zenbook"
