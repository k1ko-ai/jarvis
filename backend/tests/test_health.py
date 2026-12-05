from pathlib import Path

from fastapi.testclient import TestClient


def test_health_reports_service_and_database(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["env"] == "test"
    assert body["kill_switch"] is False


def test_health_is_degraded_when_database_is_missing(client: TestClient, tmp_path: Path) -> None:
    client.app.state.database_path = tmp_path / "missing.db"  # type: ignore[attr-defined]

    body = client.get("/api/v1/health").json()

    assert body["status"] == "degraded"
    assert body["db"] == "unavailable"


def test_database_and_logs_are_created_in_data_dir(client: TestClient, data_dir: Path) -> None:
    assert (data_dir / "jarvis.db").is_file()
    assert (data_dir / "logs" / "jarvis.log").is_file()
