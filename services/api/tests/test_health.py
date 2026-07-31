from fastapi.testclient import TestClient

from afos_api.main import app


def test_health() -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "afos-api",
        "version": "0.1.0",
    }

