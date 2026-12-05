from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.conftest import TEST_PIN, Device, make_settings, pair_device, ws_headers


def test_settings_persist_across_restart(data_dir: Path) -> None:
    settings = make_settings(data_dir)
    with TestClient(create_app(settings, secret_store=MemorySecretStore())) as c:
        device = pair_device(c)
        response = c.put(
            "/api/v1/settings",
            json={
                "language": "uz",
                "timezone": "Europe/Berlin",
                "auto_lock_minutes": 5,
                "display_name": "Owner",
            },
            headers=device.headers,
        )
        assert response.status_code == 200
    with TestClient(create_app(settings, secret_store=MemorySecretStore())) as c:
        # Sessions are memory-only: the device signs in again with its token and the PIN.
        session = c.post("/api/v1/auth/session", json={"device_token": device.device_token, "pin": TEST_PIN})
        headers = {"Authorization": f"Bearer {session.json()['session_token']}"}
        body = c.get("/api/v1/settings", headers=headers).json()
        assert body == {
            "display_name": "Owner",
            "language": "uz",
            "timezone": "Europe/Berlin",
            "auto_lock_minutes": 5,
            "pin_set": True,
        }
        assert session.json()["auto_lock_minutes"] == 5


def test_invalid_settings_are_rejected(client: TestClient, owner: Device) -> None:
    assert (
        client.put("/api/v1/settings", json={"timezone": "Mars/Base"}, headers=owner.headers).status_code
        == 422
    )
    assert client.put("/api/v1/settings", json={"language": "de"}, headers=owner.headers).status_code == 422
    assert (
        client.put("/api/v1/settings", json={"auto_lock_minutes": 0}, headers=owner.headers).status_code
        == 422
    )


def test_workspace_crud_and_archive(client: TestClient, owner: Device, personal_ws: str) -> None:
    created = client.post(
        "/api/v1/workspaces",
        json={"name": "Synthetic Travel LLC", "contains_client_pii": True},
        headers=owner.headers,
    )
    assert created.status_code == 201
    ws = created.json()
    assert ws["contains_client_pii"] is True
    assert (
        client.post(
            "/api/v1/workspaces", json={"name": "Synthetic Travel LLC"}, headers=owner.headers
        ).status_code
        == 409
    )
    renamed = client.patch(f"/api/v1/workspaces/{ws['id']}", json={"name": "Renamed"}, headers=owner.headers)
    assert renamed.json()["name"] == "Renamed"
    assert client.post(f"/api/v1/workspaces/{ws['id']}/archive", headers=owner.headers).json()["archived"]
    names = [w["name"] for w in client.get("/api/v1/workspaces", headers=owner.headers).json()["items"]]
    assert names == ["Personal"]
    assert client.post(f"/api/v1/workspaces/{personal_ws}/archive", headers=owner.headers).status_code == 409


def test_project_crud(client: TestClient, owner: Device, personal_ws: str) -> None:
    h = ws_headers(owner, personal_ws)
    project = client.post("/api/v1/projects", json={"name": "Website"}, headers=h).json()
    task = client.post(
        "/api/v1/tasks", json={"title": "Draft", "project_id": project["id"]}, headers=h
    ).json()

    listed = client.get("/api/v1/projects", headers=h).json()["items"]
    assert listed[0]["open_tasks"] == 1
    assert client.delete(f"/api/v1/projects/{project['id']}", headers=h).status_code == 409

    client.delete(f"/api/v1/tasks/{task['id']}", headers=h)
    paused = client.patch(f"/api/v1/projects/{project['id']}", json={"status": "paused"}, headers=h)
    assert paused.json()["status"] == "paused"
    assert client.delete(f"/api/v1/projects/{project['id']}", headers=h).status_code == 204
