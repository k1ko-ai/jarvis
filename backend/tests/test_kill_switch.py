import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.errors import ApiError
from app.core.runs import RunRegistry
from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.conftest import TEST_PIN, Device, make_settings, pair_device


def test_kill_broadcasts_and_blocks_until_resume_with_pin(client: TestClient, owner: Device) -> None:
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.send_json({"type": "auth", "token": owner.session_token})
        assert ws.receive_json()["kill_switch"] is False

        started = time.monotonic()
        kill = client.post("/api/v1/system/kill", headers=owner.headers)
        event = ws.receive_json()
        assert time.monotonic() - started < 1.0
        assert kill.json()["kill_switch"]["active"] is True
        assert event == {"type": "system.kill_switch", "active": True}

        assert client.get("/api/v1/health").json()["kill_switch"] is True
        assert client.app.state.runtime.runs.blocked is True  # type: ignore[attr-defined]

        wrong = client.post("/api/v1/system/resume", json={"pin": "000000"}, headers=owner.headers)
        assert wrong.status_code == 401
        assert client.get("/api/v1/system/status", headers=owner.headers).json()["kill_switch"]["active"]

        right = client.post("/api/v1/system/resume", json={"pin": TEST_PIN}, headers=owner.headers)
        assert right.status_code == 200
        assert ws.receive_json() == {"type": "system.kill_switch", "active": False}
    assert client.app.state.runtime.runs.blocked is False  # type: ignore[attr-defined]


def test_resume_without_pin_is_rejected(client: TestClient, owner: Device) -> None:
    client.post("/api/v1/system/kill", headers=owner.headers)
    assert client.post("/api/v1/system/resume", json={}, headers=owner.headers).status_code == 422


def test_kill_switch_survives_restart(data_dir: Path) -> None:
    settings = make_settings(data_dir)
    with TestClient(create_app(settings, secret_store=MemorySecretStore())) as c:
        device = pair_device(c)
        c.post("/api/v1/system/kill", headers=device.headers)
    with TestClient(create_app(settings, secret_store=MemorySecretStore())) as c:
        assert c.get("/api/v1/health").json()["kill_switch"] is True
        assert c.app.state.runtime.runs.blocked is True  # type: ignore[attr-defined]


def test_kill_and_resume_are_audited(client: TestClient, owner: Device) -> None:
    client.post("/api/v1/system/kill", headers=owner.headers)
    client.post("/api/v1/system/resume", json={"pin": TEST_PIN}, headers=owner.headers)
    actions = [e["action"] for e in client.get("/api/v1/audit", headers=owner.headers).json()["items"]]
    assert "kill_switch.on" in actions and "kill_switch.off" in actions


async def test_run_registry_cancels_in_flight_runs_and_blocks_new_ones() -> None:
    registry = RunRegistry()
    task = registry.start("run-1", asyncio.sleep(60))
    await asyncio.sleep(0)

    started = time.monotonic()
    assert registry.cancel_all() == 1
    registry.blocked = True
    with pytest.raises(asyncio.CancelledError):
        await task
    assert time.monotonic() - started < 1.0

    with pytest.raises(ApiError) as blocked:
        registry.start("run-2", asyncio.sleep(0))
    assert blocked.value.code == "kill_switch_active"


async def test_shutdown_waits_for_cancelled_runs_to_finish() -> None:
    registry = RunRegistry()
    saved: list[str] = []

    async def run() -> None:
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            await asyncio.sleep(0.05)  # e.g. saving the partial answer
            saved.append("partial")

    registry.start("run-1", run())
    await asyncio.sleep(0)
    assert await registry.shutdown(grace_s=2) == 0
    assert saved == ["partial"]
