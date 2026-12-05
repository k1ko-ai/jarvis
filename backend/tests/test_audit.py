import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Device


def _db(client: TestClient) -> sqlite3.Connection:
    return sqlite3.connect(client.app.state.database_path)  # type: ignore[attr-defined]


def test_audit_records_auth_and_settings(client: TestClient, owner: Device) -> None:
    client.put("/api/v1/settings", json={"language": "en"}, headers=owner.headers)
    actions = [e["action"] for e in client.get("/api/v1/audit", headers=owner.headers).json()["items"]]
    assert {"auth.bootstrap", "auth.session", "auth.pin_set", "settings.update"} <= set(actions)


def test_audit_is_append_only(client: TestClient, owner: Device) -> None:
    with _db(client) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE audit_log SET action = 'x'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM audit_log")


def test_verify_passes_on_untouched_chain(client: TestClient, owner: Device) -> None:
    body = client.get("/api/v1/audit/verify", headers=owner.headers).json()
    assert body["ok"] is True
    assert body["checked"] >= 3


def test_verify_detects_edited_row(client: TestClient, owner: Device) -> None:
    with _db(client) as connection:
        connection.execute("DROP TRIGGER audit_no_update")
        connection.execute("UPDATE audit_log SET data_json = '{\"forged\": true}' WHERE id = 2")

    body = client.get("/api/v1/audit/verify", headers=owner.headers).json()

    assert body == {"ok": False, "checked": 1, "broken_at": 2}


def test_verify_detects_deleted_row(client: TestClient, owner: Device) -> None:
    with _db(client) as connection:
        connection.execute("DROP TRIGGER audit_no_delete")
        connection.execute("DELETE FROM audit_log WHERE id = 2")

    body = client.get("/api/v1/audit/verify", headers=owner.headers).json()

    assert body["ok"] is False
    assert body["broken_at"] == 3


def test_audit_data_is_redacted(client: TestClient, owner: Device) -> None:
    client.post(
        "/api/v1/workspaces",
        json={"name": "Acme sk-ant-api03-abcdefghijklmnopqrstuv"},
        headers=owner.headers,
    )
    with _db(client) as connection:
        rows = [
            r[0] for r in connection.execute("SELECT data_json FROM audit_log WHERE data_json IS NOT NULL")
        ]
    assert not any("abcdefghijklmnop" in r for r in rows)


def test_audit_pagination(client: TestClient, owner: Device) -> None:
    first = client.get("/api/v1/audit?limit=2", headers=owner.headers).json()
    assert len(first["items"]) == 2
    second = client.get(f"/api/v1/audit?limit=2&before={first['next_cursor']}", headers=owner.headers).json()
    assert second["items"][0]["id"] < first["items"][-1]["id"]
