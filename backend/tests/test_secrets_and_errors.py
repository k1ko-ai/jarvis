import logging
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.main import create_app
from app.platform.secrets import EnvSecretStore, MemorySecretStore, create_secret_store
from tests.conftest import Device, make_settings, pair_device

SYNTHETIC_SECRET = "synthetic-value-7Hq2Zk9Lm3Xp"


def test_secret_value_never_leaves_the_store(data_dir: Path, caplog: pytest.LogCaptureFixture) -> None:
    store = MemorySecretStore()
    with TestClient(create_app(make_settings(data_dir), secret_store=store)) as c:
        device = pair_device(c)
        put = c.put(
            "/api/v1/secrets/openai.api_key", json={"value": SYNTHETIC_SECRET}, headers=device.headers
        )
        assert put.status_code == 204
        listing = c.get("/api/v1/secrets", headers=device.headers)
        audit = c.get("/api/v1/audit", headers=device.headers)
        db_dump = "\n".join(__import__("sqlite3").connect(c.app.state.database_path).iterdump())

    assert store.get("openai.api_key") == SYNTHETIC_SECRET
    assert listing.json()["items"] == [{"name": "openai.api_key", "set": True}]
    for text in (listing.text, audit.text, db_dump, (data_dir / "logs" / "jarvis.log").read_text("utf-8")):
        assert SYNTHETIC_SECRET not in text


def test_secret_delete(client: TestClient, owner: Device) -> None:
    client.put("/api/v1/secrets/x", json={"value": "v"}, headers=owner.headers)
    assert client.delete("/api/v1/secrets/x", headers=owner.headers).status_code == 204
    assert client.delete("/api/v1/secrets/x", headers=owner.headers).status_code == 404


def test_bad_secret_name(client: TestClient, owner: Device) -> None:
    assert (
        client.put("/api/v1/secrets/Bad Name", json={"value": "v"}, headers=owner.headers).status_code == 422
    )


def test_env_store_is_read_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_SECRET_OPENAI_API_KEY", "x")
    store = create_secret_store("env", "keyring")
    assert isinstance(store, EnvSecretStore)
    assert store.names() == ["openai_api_key"]
    assert store.get("openai.api_key") == "x"
    with pytest.raises(Exception, match="environment"):
        store.set("a", "b")


def test_error_format_for_unknown_route_and_validation(client: TestClient, owner: Device) -> None:
    missing = client.get("/api/v1/does-not-exist", headers=owner.headers)
    invalid = client.post("/api/v1/workspaces", json={"name": ""}, headers=owner.headers)

    assert missing.status_code == 404
    assert set(missing.json()["error"]) == {"code", "message", "details"}
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"


def test_unhandled_error_is_500_with_safe_message(data_dir: Path) -> None:
    app = create_app(make_settings(data_dir), secret_store=MemorySecretStore())
    boom = APIRouter()

    @boom.get("/api/v1/boom")
    async def _boom() -> None:
        raise RuntimeError("password=hunter2 leaked?")

    app.router.routes.insert(0, boom.routes[0])
    with TestClient(app, raise_server_exceptions=False) as c:
        response = c.get("/api/v1/boom")
    assert response.status_code == 500
    assert response.json()["error"] == {"code": "internal_error", "message": "Internal error", "details": {}}
    assert "hunter2" not in response.text


def test_spa_fallback_serves_index(data_dir: Path) -> None:
    dist = data_dir / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>jarvis</html>", "utf-8")
    (dist / "app.js").write_text("console.log(1)", "utf-8")
    with TestClient(
        create_app(make_settings(data_dir, frontend_dist=dist), secret_store=MemorySecretStore())
    ) as c:
        assert c.get("/").text == "<html>jarvis</html>"
        assert c.get("/tasks").text == "<html>jarvis</html>"
        assert c.get("/app.js").text == "console.log(1)"
        assert c.get("/api/v1/nope").status_code == 404
        (data_dir / "outside.txt").write_text("outside-secret", "utf-8")
        assert "outside-secret" not in c.get("/..%2Foutside.txt").text


def test_launch_link_goes_to_console_not_log(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with TestClient(
        create_app(make_settings(data_dir), secret_store=MemorySecretStore(), print_launch_link=True)
    ):
        pass
    out = capsys.readouterr().out
    assert "#launch=" in out
    code = out.split("#launch=")[1].split()[0]
    for handler in logging.getLogger().handlers:
        handler.flush()
    assert code not in (data_dir / "logs" / "jarvis.log").read_text("utf-8")
