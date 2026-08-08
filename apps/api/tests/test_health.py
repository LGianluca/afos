from fastapi.testclient import TestClient

from afos_api.main import app, create_app


def test_health() -> None:
    for application in (app, create_app()):
        response = TestClient(application).get("/health")
        assert response.status_code == 200
        assert response.json() == {
            "status": "ok",
            "service": "afos-api",
            "version": "0.1.0",
        }
