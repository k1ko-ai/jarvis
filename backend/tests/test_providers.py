"""Settings → AI Providers API: keys, test connection, models, roles, budgets, PII allow-list."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text as sql

from app.llm.fake import FakeLLMProvider
from app.main import create_app
from app.memory.crypto import KEY_SECRET_NAME
from app.platform.secrets import MemorySecretStore, ReadOnlySecretStore
from tests.conftest import Device, FakeClock, make_settings, pair_device

SYNTHETIC_KEY = "sk-SYNTHETIC-provider-key-9f8e7d6c5b4a"


class FakeFactory:
    """Stands in for build_provider: one FakeLLMProvider per provider id."""

    def __init__(self) -> None:
        self.instances: dict[str, FakeLLMProvider] = {}
        self.keys_seen: list[str | None] = []
        self.fail_models: dict[str, str] = {}

    def __call__(self, *, kind: str, provider_id: str, api_key: str | None, **_: Any) -> FakeLLMProvider:
        self.keys_seen.append(api_key)
        fake = FakeLLMProvider(provider_id, models=(f"{provider_id}-small", f"{provider_id}-large"))
        fake.list_models_error = self.fail_models.get(provider_id)  # type: ignore[assignment]
        self.instances[provider_id] = fake
        return fake


@pytest.fixture
def factory() -> FakeFactory:
    return FakeFactory()


@pytest.fixture
def secrets() -> MemorySecretStore:
    return MemorySecretStore()


@pytest.fixture
def app_client(
    data_dir: Path, clock: FakeClock, factory: FakeFactory, secrets: MemorySecretStore
) -> Iterator[TestClient]:
    app = create_app(make_settings(data_dir), secret_store=secrets, clock=clock, provider_factory=factory)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def me(app_client: TestClient) -> Device:
    return pair_device(app_client, "Laptop")


def add(client: TestClient, me: Device, provider_id: str = "openai", **extra: Any) -> dict[str, Any]:
    body = {
        "id": provider_id,
        "kind": "openai",
        "display_name": provider_id.title(),
        "api_key": SYNTHETIC_KEY,
    }
    body.update(extra)
    response = client.post("/api/v1/providers", json=body, headers=me.headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_key_goes_to_secret_store_and_never_comes_back(
    app_client: TestClient, me: Device, secrets: MemorySecretStore, data_dir: Path
) -> None:
    created = add(app_client, me)
    assert created["key_set"] is True and created["is_default"] is True
    assert secrets.get("provider.openai.api_key") == SYNTHETIC_KEY

    outputs = [
        app_client.get("/api/v1/providers", headers=me.headers).text,
        app_client.get("/api/v1/providers/status", headers=me.headers).text,
        app_client.get("/api/v1/audit", headers=me.headers).text,
        app_client.get("/api/v1/secrets", headers=me.headers).text,
        json.dumps(created),
    ]
    for text in outputs:
        assert SYNTHETIC_KEY not in text
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        dump = "\n".join(connection.iterdump())
    assert SYNTHETIC_KEY not in dump
    log_text = (data_dir / "logs" / "jarvis.log").read_text(encoding="utf-8")
    assert "startup" in log_text  # the log is really being read
    assert SYNTHETIC_KEY not in log_text


def test_create_validation_and_duplicates(app_client: TestClient, me: Device) -> None:
    add(app_client, me)
    dup = app_client.post(
        "/api/v1/providers", json={"id": "openai", "kind": "openai", "display_name": "x"}, headers=me.headers
    )
    assert dup.status_code == 409
    bad_id = app_client.post(
        "/api/v1/providers", json={"id": "Bad Id", "kind": "openai", "display_name": "x"}, headers=me.headers
    )
    assert bad_id.status_code == 422
    no_url = app_client.post(
        "/api/v1/providers",
        json={"id": "local", "kind": "openai_compatible", "display_name": "x"},
        headers=me.headers,
    )
    assert no_url.status_code == 422
    local = app_client.post(
        "/api/v1/providers",
        json={
            "id": "local",
            "kind": "openai_compatible",
            "display_name": "Local",
            "base_url": "http://127.0.0.1:11434/v1",
        },
        headers=me.headers,
    )
    assert local.status_code == 201 and local.json()["key_set"] is True  # local servers need no key


def test_test_button_lists_models_and_sets_status(
    app_client: TestClient, me: Device, factory: FakeFactory
) -> None:
    add(app_client, me)
    result = app_client.post("/api/v1/providers/openai/test", headers=me.headers).json()
    assert result["ok"] is True and result["models"] == 2
    assert factory.keys_seen[-1] == SYNTHETIC_KEY
    models = app_client.get("/api/v1/providers/openai/models", headers=me.headers).json()
    assert [m["id"] for m in models["items"]] == ["openai-small", "openai-large"]

    factory.fail_models["openai"] = "auth"
    app_client.put(
        "/api/v1/providers/openai/key", json={"api_key": "sk-SYNTHETIC-other-key"}, headers=me.headers
    )
    failed = app_client.post("/api/v1/providers/openai/test", headers=me.headers).json()
    assert failed["ok"] is False and failed["error"]["code"] == "provider_auth"
    status = app_client.get("/api/v1/providers/status", headers=me.headers).json()
    assert status["providers"][0]["status"] == "error"


def test_test_without_key_reports_auth_error(app_client: TestClient, me: Device) -> None:
    add(app_client, me, api_key=None)
    result = app_client.post("/api/v1/providers/openai/test", headers=me.headers).json()
    assert result["ok"] is False and result["error"]["code"] == "provider_auth"


def test_roles_assignment_availability_and_no_restart(app_client: TestClient, me: Device) -> None:
    add(app_client, me)
    add(app_client, me, "anthropic", kind="anthropic")
    roles = app_client.get("/api/v1/model-roles", headers=me.headers).json()["items"]
    assert [r["role"] for r in roles][:2] == ["main", "reasoning"] and all(
        r["provider_id"] is None for r in roles
    )

    app_client.post("/api/v1/providers/openai/test", headers=me.headers)
    updated = app_client.put(
        "/api/v1/model-roles",
        json={
            "main": {
                "provider_id": "openai",
                "model": "openai-small",
                "fallback_provider_id": "anthropic",
                "fallback_model": "anthropic-small",
                "fallback_policy": "ask",
            },
            "fast": {"provider_id": "openai", "model": "gpt-does-not-exist", "fallback_policy": "auto"},
        },
        headers=me.headers,
    ).json()["items"]
    by_role = {r["role"]: r for r in updated}
    assert by_role["main"]["model_status"] == "available"
    assert by_role["fast"]["model_status"] == "unavailable"

    half = app_client.put("/api/v1/model-roles", json={"main": {"provider_id": "openai"}}, headers=me.headers)
    assert half.status_code == 422
    unknown = app_client.put("/api/v1/model-roles", json={"boss": {}}, headers=me.headers)
    assert unknown.status_code == 422
    missing = app_client.put(
        "/api/v1/model-roles", json={"main": {"provider_id": "nope", "model": "x"}}, headers=me.headers
    )
    assert missing.status_code == 404


def test_delete_provider_unassigns_roles_and_removes_key(
    app_client: TestClient, me: Device, secrets: MemorySecretStore
) -> None:
    add(app_client, me)
    app_client.put(
        "/api/v1/model-roles",
        json={"main": {"provider_id": "openai", "model": "openai-small"}},
        headers=me.headers,
    )
    assert app_client.delete("/api/v1/providers/openai", headers=me.headers).status_code == 204
    assert secrets.get("provider.openai.api_key") is None
    main = app_client.get("/api/v1/model-roles", headers=me.headers).json()["items"][0]
    assert (main["provider_id"], main["model"]) == (None, None)


def test_default_provider_is_unique(app_client: TestClient, me: Device) -> None:
    add(app_client, me)
    add(app_client, me, "google", kind="google")
    app_client.patch("/api/v1/providers/google", json={"is_default": True}, headers=me.headers)
    items = app_client.get("/api/v1/providers", headers=me.headers).json()["items"]
    assert {p["id"]: p["is_default"] for p in items} == {"openai": False, "google": True}


def test_budget_and_pricing(app_client: TestClient, me: Device) -> None:
    add(app_client, me, monthly_budget_usd=5)
    patched = app_client.patch(
        "/api/v1/providers/openai",
        json={"pricing": {"openai-small": {"in_per_mtok": 1.5, "out_per_mtok": 6}}},
        headers=me.headers,
    ).json()
    assert patched["pricing"]["openai-small"]["out_per_mtok"] == 6
    assert patched["budget"] == {
        "scope": "openai",
        "limit_usd": 5.0,
        "spent_usd": 0.0,
        "ratio": 0.0,
        "state": "ok",
    }

    assert (
        app_client.put(
            "/api/v1/usage/budget", json={"monthly_budget_usd": 10}, headers=me.headers
        ).status_code
        == 200
    )
    usage = app_client.get("/api/v1/usage", headers=me.headers).json()
    assert usage["budgets"][0]["limit_usd"] == 10.0 and usage["items"] == []


def test_pii_allow_list(app_client: TestClient, me: Device) -> None:
    add(app_client, me)
    ws = app_client.post(
        "/api/v1/workspaces", json={"name": "Clients", "contains_client_pii": True}, headers=me.headers
    ).json()
    assert app_client.get(f"/api/v1/workspaces/{ws['id']}/providers", headers=me.headers).json() == {
        "contains_client_pii": True,
        "provider_ids": [],
    }
    saved = app_client.put(
        f"/api/v1/workspaces/{ws['id']}/providers", json={"provider_ids": ["openai"]}, headers=me.headers
    ).json()
    assert saved["provider_ids"] == ["openai"]
    bad = app_client.put(
        f"/api/v1/workspaces/{ws['id']}/providers", json={"provider_ids": ["ghost"]}, headers=me.headers
    )
    assert bad.status_code == 404


def test_agents_only_personal_assistant_available(app_client: TestClient, me: Device) -> None:
    agents = app_client.get("/api/v1/agents", headers=me.headers).json()
    assert len(agents["items"]) == 11
    assert [a["id"] for a in agents["items"] if a["available"]] == ["personal_assistant"]


def test_endpoints_require_auth(app_client: TestClient) -> None:
    for method, path in (
        ("get", "/api/v1/providers"),
        ("post", "/api/v1/providers/openai/test"),
        ("get", "/api/v1/model-roles"),
        ("get", "/api/v1/usage"),
        ("get", "/api/v1/agents"),
    ):
        assert getattr(app_client, method)(path).status_code == 401


async def test_startup_check_marks_status(app_client: TestClient, me: Device, factory: FakeFactory) -> None:
    from app.services.providers import check_all

    add(app_client, me)
    add(app_client, me, "anthropic", kind="anthropic", api_key=None)
    runtime = app_client.app.state.runtime  # type: ignore[attr-defined]
    async with runtime.sessionmaker() as session:
        await check_all(session, runtime.llm)
    status = {
        p["id"]: p for p in app_client.get("/api/v1/providers/status", headers=me.headers).json()["providers"]
    }
    assert status["openai"]["status"] == "ok"
    assert (status["anthropic"]["status"], status["anthropic"]["status_error"]) == (
        "error",
        "provider_not_configured",
    )


async def test_check_all_reports_failures_that_pass_on_their_own(
    app_client: TestClient, me: Device, factory: FakeFactory
) -> None:
    from app.services.providers import check_all

    add(app_client, me)
    runtime = app_client.app.state.runtime  # type: ignore[attr-defined]
    async with runtime.sessionmaker() as session:
        assert await check_all(session, runtime.llm) is False
    factory.instances["openai"].list_models_error = "auth"  # a wrong key does not fix itself
    async with runtime.sessionmaker() as session:
        assert await check_all(session, runtime.llm) is False
    factory.instances["openai"].list_models_error = "connection"  # no network yet after sleep
    async with runtime.sessionmaker() as session:
        assert await check_all(session, runtime.llm) is True


async def test_a_slow_provider_check_does_not_block_other_writes(
    app_client: TestClient, me: Device, factory: FakeFactory
) -> None:
    """F-10: woken from sleep with no Wi-Fi yet, the check waited on the network while holding
    the write lock, and the daily backup's audit write failed with "database is locked"."""
    import asyncio

    from app.services import audit
    from app.services.providers import check_all

    add(app_client, me)
    runtime = app_client.app.state.runtime  # type: ignore[attr-defined]
    async with runtime.sessionmaker() as session:
        await check_all(session, runtime.llm)  # builds the fake adapter
    fake = factory.instances["openai"]
    waiting, network_up = asyncio.Event(), asyncio.Event()
    real_list_models = fake.list_models

    async def slow_list_models() -> Any:
        waiting.set()
        await network_up.wait()
        return await real_list_models()

    fake.list_models = slow_list_models  # type: ignore[method-assign]

    async def check() -> bool:
        async with runtime.sessionmaker() as session:
            return await check_all(session, runtime.llm)

    checking = asyncio.create_task(check())
    try:
        await asyncio.wait_for(waiting.wait(), 5)
        async with runtime.sessionmaker() as other:  # e.g. the daily backup's audit entry
            await audit.append(other, "backup.create", actor="jarvis", target="test.jbak", data={})
            await asyncio.wait_for(other.commit(), 2)  # busy_timeout is 5 s: must not wait for the check
    finally:
        network_up.set()
    assert await checking is False
    status = {
        p["id"]: p for p in app_client.get("/api/v1/providers/status", headers=me.headers).json()["providers"]
    }
    assert status["openai"]["status"] == "ok"


async def test_background_check_retries_soon_after_a_network_failure(
    app_client: TestClient, me: Device, factory: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-6: woken from sleep, the check ran before Wi-Fi was up. Try again in a minute, not an hour."""
    import asyncio

    from app import main as main_module

    add(app_client, me)
    runtime = app_client.app.state.runtime  # type: ignore[attr-defined]
    hourly = runtime.settings.model_copy(update={"llm_check_interval_s": 3600})
    monkeypatch.setattr(runtime, "settings", hourly)
    factory.fail_models["openai"] = "connection"
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        factory.instances["openai"].list_models_error = None  # the network is up now
        if len(sleeps) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(main_module.asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        await main_module._check_providers_forever(runtime)
    assert sleeps == [60, 3600]
    status = {
        p["id"]: p for p in app_client.get("/api/v1/providers/status", headers=me.headers).json()["providers"]
    }
    assert (status["openai"]["status"], status["openai"]["status_error"]) == ("ok", None)


def _journal(client: TestClient, me: Device, action: str) -> list[dict[str, Any]]:
    return list(client.get("/api/v1/audit", params={"action": action}, headers=me.headers).json()["items"])


async def test_key_saved_shows_when_the_owner_saved_it_not_when_it_was_checked(
    app_client: TestClient, me: Device, clock: FakeClock
) -> None:
    """D-65: «ключ сохранён 21 дек., 19:51» was the time of the startup check, not of a new key."""
    from app.services.providers import check_all

    add(app_client, me)
    [saved] = [e for e in _journal(app_client, me, "secret.set") if e["target"] == "provider.openai.api_key"]
    provider = app_client.get("/api/v1/providers", headers=me.headers).json()["items"][0]
    assert provider["key_saved_at"] == saved["ts"]
    runtime = app_client.app.state.runtime  # type: ignore[attr-defined]
    async with runtime.sessionmaker() as session:
        changed_before = await session.scalar(sql("select updated_at from providers where id = 'openai'"))
    async with runtime.sessionmaker() as session:
        await check_all(session, runtime.llm)
    after = app_client.get("/api/v1/providers", headers=me.headers).json()["items"][0]
    assert after["status"] == "ok" and after["status_checked_at"] != saved["ts"]
    assert after["key_saved_at"] == saved["ts"]  # the check did not touch the key's date
    async with runtime.sessionmaker() as session:
        assert (
            await session.scalar(sql("select updated_at from providers where id = 'openai'"))
            == changed_before
        )

    replaced = app_client.put(
        "/api/v1/providers/openai/key", json={"api_key": "sk-SYNTHETIC-other-key"}, headers=me.headers
    )
    assert replaced.status_code == 204
    [latest, *_] = [
        e for e in _journal(app_client, me, "secret.set") if e["target"] == "provider.openai.api_key"
    ]
    assert latest["data"]["device_id"] == me.device_id
    assert (
        app_client.get("/api/v1/providers", headers=me.headers).json()["items"][0]["key_saved_at"]
        == latest["ts"]
    )

    assert app_client.delete("/api/v1/providers/openai/key", headers=me.headers).status_code == 204
    [deleted] = _journal(app_client, me, "secret.delete")
    assert deleted["target"] == "provider.openai.api_key"
    assert app_client.get("/api/v1/providers", headers=me.headers).json()["items"][0]["key_saved_at"] is None


def test_the_memory_key_created_on_first_start_is_in_the_journal(app_client: TestClient, me: Device) -> None:
    [created] = [e for e in _journal(app_client, me, "secret.set") if e["target"] == KEY_SECRET_NAME]
    assert created["actor"] == "jarvis" and created["data"] == {"source": "jarvis"}


def test_a_test_build_reads_the_owner_keys_but_cannot_change_them(
    data_dir: Path, clock: FakeClock, factory: FakeFactory
) -> None:
    """D-65: the Credential Manager is shared; a test build (worktree, copy of the data) is read-only."""
    owner = MemorySecretStore()
    owner.set("provider.openai.api_key", SYNTHETIC_KEY)
    store = ReadOnlySecretStore(owner, "worktree")
    app = create_app(make_settings(data_dir), secret_store=store, clock=clock, provider_factory=factory)
    with TestClient(app) as client:
        me = pair_device(client, "Laptop")
        add(client, me, api_key=None)
        assert client.get("/api/v1/providers", headers=me.headers).json()["items"][0]["key_set"] is True
        assert client.post("/api/v1/providers/openai/test", headers=me.headers).json()["ok"] is True
        assert factory.keys_seen[-1] == SYNTHETIC_KEY  # the real key is read, for checks with the real model

        replace = client.put(
            "/api/v1/providers/openai/key", json={"api_key": "sk-SYNTHETIC-other-key"}, headers=me.headers
        )
        delete = client.delete("/api/v1/providers/openai/key", headers=me.headers)
        generic = client.put("/api/v1/secrets/some.token", json={"value": "SYNTHETIC"}, headers=me.headers)
        for response in (replace, delete, generic):
            assert response.status_code == 409
            assert response.json()["error"]["code"] == "secret_store_read_only"
        client.delete("/api/v1/providers/openai", headers=me.headers)  # deleting the provider keeps the key
        assert _journal(client, me, "secret.set") == [] and _journal(client, me, "secret.delete") == []
    assert owner.get("provider.openai.api_key") == SYNTHETIC_KEY
    assert owner.names() == ["provider.openai.api_key"]  # no memory key written either
