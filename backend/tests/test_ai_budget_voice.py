"""F-35: the live conversation and OpenAI speech recognition are part of the AI budget — the OpenAI
provider's and the global one — and stop at it, like chat requests. Synthetic data only."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.platform.secrets import MemorySecretStore
from app.voice import service as voice_svc
from app.voice import talk as talk_svc
from app.voice.base import FALLBACK_CODES, VoiceError
from app.voice.fake import FakeRealtimeFactory, say
from tests.chat_helpers import ScriptedFactory, add_provider
from tests.conftest import Device, FakeClock, make_settings, pair_device
from tests.test_voice_talk import HALF_SECOND, OPEN, events, start


@pytest.fixture
def realtime() -> FakeRealtimeFactory:
    return FakeRealtimeFactory()


@pytest.fixture
def app_client(data_dir: Path, clock: FakeClock, realtime: FakeRealtimeFactory) -> Iterator[TestClient]:
    app = create_app(
        make_settings(data_dir),
        secret_store=MemorySecretStore(),
        clock=clock,
        provider_factory=ScriptedFactory(),
        talk_factory=realtime,
    )
    with TestClient(app) as test_client:
        yield test_client
        while OPEN:
            OPEN.pop().__exit__(None, None, None)


@pytest.fixture
def me(app_client: TestClient) -> Device:
    me = pair_device(app_client, "iPhone")
    add_provider(app_client, me, "open-ai", monthly_budget_usd=5)
    return me


def in_app(client: TestClient, work: Any) -> Any:
    """Run ``work(db)`` in the app's own event loop and database."""

    async def run() -> Any:
        async with client.app.state.runtime.sessionmaker() as db:  # type: ignore[attr-defined]
            result = await work(db)
            await db.commit()
            return result

    return client.portal.call(run)  # type: ignore[union-attr]


def spent_by_voice(client: TestClient, talk_usd: float, openai_stt_seconds: float = 0.0) -> None:
    async def work(db: Any) -> None:
        await talk_svc.add_usage(db, usd=talk_usd)
        if openai_stt_seconds:
            await voice_svc.add_usage(db, stt_seconds=openai_stt_seconds, engine="openai")

    in_app(client, work)


def budgets(client: TestClient, me: Device) -> dict[str, dict[str, Any]]:
    data = client.get("/api/v1/system/map", headers=me.headers).json()
    openai = next(s for s in data["services"] if s["id"] == "provider:open-ai")
    return {b["scope"]: b for b in openai["limits"] if b["scope"] in ("open-ai", "global")}


def ws_id(client: TestClient, me: Device) -> str:
    items = client.get("/api/v1/workspaces", headers=me.headers).json()["items"]
    return str(next(w["id"] for w in items if w["kind"] == "personal"))


def test_the_conversation_and_openai_recognition_count_in_the_budgets(
    app_client: TestClient, me: Device
) -> None:
    # the owner's case (2026-12-19): the map showed $0.00 of $5.00 after $1.09 of live conversation
    spent_by_voice(app_client, talk_usd=1.09, openai_stt_seconds=3600)  # + one hour at $0.27
    got = budgets(app_client, me)
    assert got["open-ai"]["spent_usd"] == pytest.approx(1.36)
    assert got["open-ai"]["limit_usd"] == 5
    assert got["global"]["spent_usd"] == pytest.approx(1.36)
    providers = app_client.get("/api/v1/usage", params={"period": "month"}, headers=me.headers).json()
    assert next(b for b in providers["budgets"] if b["scope"] == "global")["spent_usd"] == pytest.approx(1.36)


def test_at_the_global_ceiling_talk_and_openai_recognition_stop(app_client: TestClient, me: Device) -> None:
    put = app_client.put("/api/v1/usage/budget", json={"monthly_budget_usd": 1.0}, headers=me.headers)
    assert put.status_code == 200
    spent_by_voice(app_client, talk_usd=1.09)
    ws = start(app_client, me, ws_id(app_client, me))
    assert ws.receive_json() == {"type": "error", "code": "budget_exceeded"}

    async def recognise(db: Any) -> str:
        settings = await voice_svc.read_settings(db)
        try:
            await voice_svc.check_limit(db, settings, stt_seconds=5, engine="openai")
        except VoiceError as exc:
            return exc.code
        await voice_svc.check_limit(db, settings, stt_seconds=5, engine="azure")  # Azure is not OpenAI
        return "allowed"

    assert in_app(app_client, recognise) == "budget_exceeded"
    assert "budget_exceeded" in FALLBACK_CODES  # another recogniser takes over


def test_a_conversation_ends_when_it_spends_the_budget(
    app_client: TestClient, me: Device, realtime: FakeRealtimeFactory
) -> None:
    app_client.put("/api/v1/usage/budget", json={"monthly_budget_usd": 0.0005}, headers=me.headers)
    realtime.turns = [say("SYNTHETIC привет", "SYNTHETIC Здравствуйте!")]
    ws = start(app_client, me, ws_id(app_client, me))
    assert ws.receive_json()["type"] == "ready"
    ws.send_bytes(HALF_SECOND)
    seen, _ = events(ws, "end")
    assert seen[-1]["reason"] == "budget"
