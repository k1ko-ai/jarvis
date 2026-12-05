from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, check_bind_host
from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.conftest import make_settings


def test_loopback_is_the_only_default_bind() -> None:
    assert Settings().host == "127.0.0.1"
    assert check_bind_host(Settings()) is None


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "localhost", "::"])
def test_non_loopback_bind_is_refused(host: str) -> None:
    with pytest.raises(ValueError, match="refusing to bind"):
        check_bind_host(Settings(host=host))


def test_non_loopback_bind_needs_explicit_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_ALLOW_NON_LOOPBACK", "1")
    warning = check_bind_host(Settings(host="0.0.0.0"))
    assert warning is not None and "JARVIS_ALLOW_NON_LOOPBACK" in warning


def test_main_exits_on_non_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import main as main_module

    monkeypatch.setenv("JARVIS_HOST", "0.0.0.0")
    with pytest.raises(SystemExit, match="refusing to bind"):
        main_module.main()


def test_foreign_origin_gets_403(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


@pytest.mark.parametrize(
    "origin", ["http://127.0.0.1:1420", "http://127.0.0.1:8000", "http://localhost:5173", "tauri://localhost"]
)
def test_allowed_origins_pass(client: TestClient, origin: str) -> None:
    assert client.get("/api/v1/health", headers={"Origin": origin}).status_code == 200


@pytest.mark.parametrize("origin", ["http://127.0.0.1.evil.com", "http://127.0.0.1:80abc", "null"])
def test_lookalike_origins_are_rejected(client: TestClient, origin: str) -> None:
    assert client.get("/api/v1/health", headers={"Origin": origin}).status_code == 403


def test_foreign_host_gets_403(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Host": "jarvis.attacker.example"})
    assert response.status_code == 403


def test_origin_list_comes_from_config(data_dir: Path) -> None:
    settings = make_settings(data_dir, allowed_origins=["https://jarvis.tailnet-x.ts.net"])
    with TestClient(create_app(settings, secret_store=MemorySecretStore())) as c:
        assert (
            c.get("/api/v1/health", headers={"Origin": "https://jarvis.tailnet-x.ts.net"}).status_code == 200
        )
        assert c.get("/api/v1/health", headers={"Origin": "http://127.0.0.1:1420"}).status_code == 403


def test_foreign_origin_websocket_is_refused(client: TestClient) -> None:
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/ws", headers={"Origin": "https://evil.example"}):
            pass


PROTECTED = [
    ("get", "/api/v1/system/status"),
    ("post", "/api/v1/system/kill"),
    ("get", "/api/v1/settings"),
    ("get", "/api/v1/workspaces"),
    ("get", "/api/v1/devices"),
    ("get", "/api/v1/audit"),
    ("get", "/api/v1/audit/verify"),
    ("get", "/api/v1/secrets"),
    ("get", "/api/v1/projects"),
    ("get", "/api/v1/tasks"),
]


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_no_token_gets_401(client: TestClient, method: str, path: str) -> None:
    response = getattr(client, method)(path)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_loopback_client_without_token_is_not_trusted(data_dir: Path) -> None:
    """A request from 127.0.0.1 is treated like any other: no token, no access."""
    app = create_app(make_settings(data_dir), secret_store=MemorySecretStore())
    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as c:
        assert c.get("/api/v1/system/status").status_code == 401
        assert c.get("/api/v1/health").status_code == 200


def test_garbage_token_gets_401(client: TestClient) -> None:
    response = client.get("/api/v1/settings", headers={"Authorization": "Bearer not-a-session"})
    assert response.status_code == 401
