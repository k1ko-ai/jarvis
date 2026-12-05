from fastapi.testclient import TestClient


def test_health_reports_service_and_database(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "0.0.1",
        "env": "dev",
        "db": "ok",
    }
