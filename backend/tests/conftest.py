import logging
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.platform.secrets import MemorySecretStore

JARVIS_ENV_VARS = (
    "JARVIS_ENV",
    "JARVIS_HOST",
    "JARVIS_PORT",
    "JARVIS_LOG_LEVEL",
    "JARVIS_DATA_DIR",
    "JARVIS_CONFIG_FILE",
    "JARVIS_ALLOW_NON_LOOPBACK",
    "JARVIS_ALLOWED_ORIGINS",
    "JARVIS_ALLOWED_HOSTS",
    "JARVIS_SECRET_BACKEND",
)
TEST_PIN = "482915"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Tests must not depend on the developer's own JARVIS_* variables."""
    for name in JARVIS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    yield
    # Close log files so Windows can delete the temporary folders.
    root_logger = logging.getLogger()
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        handler.close()


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "jarvis-data"


def make_settings(data_dir: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "env": "test",
        "data_dir": data_dir,
        "frontend_dist": data_dir / "no-frontend",
        "allowed_hosts": ["testserver", "127.0.0.1:*"],
        "secret_backend": "memory",
        "llm_check_interval_s": 0,
        "backup_check_interval_s": 0,
        "learning_check_interval_s": 0,
        "memory_embedder": "off",  # memory tests inject a deterministic embedder
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def client(data_dir: Path, clock: FakeClock) -> Iterator[TestClient]:
    app = create_app(make_settings(data_dir), secret_store=MemorySecretStore(), clock=clock)
    with TestClient(app) as test_client:
        yield test_client


@dataclass
class Device:
    device_id: str
    device_token: str
    session_token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.session_token}"}


def pair_device(client: TestClient, name: str = "Test", pin: str | None = TEST_PIN) -> Device:
    """Launch code → device token → session; sets the PIN on the first device."""
    code = client.app.state.runtime.launch_codes.issue()  # type: ignore[attr-defined]
    boot = client.post("/api/v1/auth/bootstrap", json={"code": code, "device_name": name})
    assert boot.status_code == 201, boot.text
    device_token = boot.json()["device_token"]
    session = client.post("/api/v1/auth/session", json={"device_token": device_token, "pin": pin})
    assert session.status_code == 200, session.text
    device = Device(boot.json()["device_id"], device_token, session.json()["session_token"])
    if not session.json()["pin_set"] and pin:
        set_pin = client.post("/api/v1/auth/pin", json={"new_pin": pin}, headers=device.headers)
        assert set_pin.status_code == 200, set_pin.text
    return device


@pytest.fixture
def owner(client: TestClient) -> Device:
    return pair_device(client, "Laptop")


@pytest.fixture
def personal_ws(client: TestClient, owner: Device) -> str:
    items = client.get("/api/v1/workspaces", headers=owner.headers).json()["items"]
    return next(w["id"] for w in items if w["kind"] == "personal")


def ws_headers(device: Device, workspace_id: str) -> dict[str, str]:
    return {**device.headers, "X-Workspace-Id": workspace_id}
