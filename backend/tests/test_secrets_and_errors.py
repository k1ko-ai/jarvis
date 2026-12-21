import logging
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.core.errors import ApiError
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


@pytest.mark.parametrize(
    ("layout", "environ", "reason"),
    [
        ("main", {}, None),  # the owner's JARVIS: main folder, its own .jarvis-data
        ("main", {"JARVIS_SECRETS_READ_ONLY": "1"}, "forced"),
        ("worktree", {}, "worktree"),  # a git worktree: .git is a file
        ("copy", {}, "other_data_dir"),  # main folder, but a copy of the data
    ],
)
def test_only_the_owner_jarvis_may_change_the_shared_keys(
    tmp_path: Path, layout: str, environ: dict[str, str], reason: str | None
) -> None:
    """D-65: the Credential Manager is shared by every JARVIS of this Windows user."""
    from app.platform.secrets import guard_shared_store, read_only_reason

    repo = tmp_path / "repo"
    repo.mkdir()
    if layout == "worktree":
        (repo / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    else:
        (repo / ".git").mkdir()
    data_dir = tmp_path / "copy" if layout == "copy" else repo / ".jarvis-data"
    assert read_only_reason(data_dir, repo, environ) == reason

    shared = MemorySecretStore()
    shared.backend = "keyring"  # type: ignore[misc]
    shared.set("provider.openai.api_key", "sk-owner-SYNTHETIC")
    store = guard_shared_store(shared, data_dir, repo, environ)
    assert store.get("provider.openai.api_key") == "sk-owner-SYNTHETIC"
    assert store.names() == ["provider.openai.api_key"]
    if reason is None:
        assert store is shared and store.writable
        return
    assert store.writable is False and store.backend == "keyring"
    for change in (
        lambda: store.set("provider.openai.api_key", "x"),
        lambda: store.delete("provider.openai.api_key"),
    ):
        with pytest.raises(ApiError) as caught:
            change()
        assert (caught.value.status, caught.value.code) == (409, "secret_store_read_only")
    assert shared.get("provider.openai.api_key") == "sk-owner-SYNTHETIC"


def test_only_the_shared_keyring_is_guarded(tmp_path: Path) -> None:
    from app.platform.secrets import guard_shared_store

    memory = MemorySecretStore()  # tests and e2e: their own store, nothing shared
    assert (
        guard_shared_store(memory, tmp_path / "copy", tmp_path, {"JARVIS_SECRETS_READ_ONLY": "1"}) is memory
    )
