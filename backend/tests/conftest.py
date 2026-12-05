import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

JARVIS_ENV_VARS = (
    "JARVIS_ENV",
    "JARVIS_HOST",
    "JARVIS_PORT",
    "JARVIS_LOG_LEVEL",
    "JARVIS_DATA_DIR",
    "JARVIS_CONFIG_FILE",
)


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


@pytest.fixture
def client(data_dir: Path) -> Iterator[TestClient]:
    app = create_app(Settings(data_dir=data_dir))
    with TestClient(app) as test_client:
        yield test_client
