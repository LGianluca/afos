from fastapi.testclient import TestClient

from app.main import app, create_app


def test_health() -> None:
    for application in (app, create_app()):
        client = TestClient(application)
        expected = {
            "status": "ok",
            "service": "afos-api",
            "version": "0.1.0",
        }
        for path in ("/health", "/health/live", "/health/diagnostic"):
            response = client.get(path)
            assert response.status_code == 200
            assert response.json() == expected
