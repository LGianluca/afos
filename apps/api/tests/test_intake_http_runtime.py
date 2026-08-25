from __future__ import annotations

import warnings
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.lib.runtime_state import INTAKE_RUNTIME_STATE_KEY
from app.api.v1.routers.intake import create_intake_router
from app.main import create_app
from app.services.intake import DossierStatus

ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
WORKSPACE = "bbbbbbbb-bbbb-4bbb-8bb2-bbbbbbbbbbbb"
PROJECT = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
DOSSIER = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
USER = UUID("11111111-1111-4111-8111-111111111111")
SESSION = UUID("22222222-2222-4222-8222-222222222222")
NOW = datetime(2026, 8, 21, 18, 0, tzinfo=UTC)


class FakeAuthenticationService:
    def resolve_current_principal(self, _token):
        return SimpleNamespace(user=SimpleNamespace(user_id=USER), session_id=SESSION)


class FakeDatabaseRuntime:
    def __init__(self) -> None:
        self.session_factory = lambda: object()

    def initialize(self, _environ=None) -> None:
        pass

    def is_ready(self) -> bool:
        return True

    def dispose(self) -> None:
        pass


def test_dossier_http_create_maps_strict_request_and_security_headers() -> None:
    service = MagicMock()
    service.create_dossier.return_value = SimpleNamespace(
        dossier_id=UUID(DOSSIER),
        organization_id=UUID(ORG),
        workspace_id=UUID(WORKSPACE),
        project_id=UUID(PROJECT),
        display_name="Dossier",
        status=DossierStatus.ACTIVE,
        created_by_user_id=USER,
        created_at=NOW,
        updated_at=NOW,
    )
    runtime = SimpleNamespace(
        authentication_service=FakeAuthenticationService(),
        service=service,
    )
    application = FastAPI()
    application.include_router(create_intake_router(lambda _request: runtime))

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with TestClient(application) as client:
            response = client.post(
                f"/v1/organizations/{ORG}/workspaces/{WORKSPACE}/projects/{PROJECT}/dossiers",
                json={"display_name": "Dossier"},
                cookies={"afos_session": "opaque"},
            )

    assert response.status_code == 201
    assert response.json()["dossier_id"] == DOSSIER
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    service.create_dossier.assert_called_once()


def test_intake_runtime_is_composed_and_required_for_readiness() -> None:
    intake_service = object()
    application = create_app(
        database_runtime_factory=FakeDatabaseRuntime,
        database_environ={"AFOS_DATABASE_URL": "postgresql+psycopg://u:p@db/afos"},
        authentication_environ={"AFOS_SESSION_COOKIE_SECURE": "false"},
        intake_service_factory=lambda _session_factory: intake_service,
    )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with TestClient(application) as client:
            runtime = getattr(application.state, INTAKE_RUNTIME_STATE_KEY)
            assert runtime.service is intake_service
            assert runtime.authentication_service is not None
            assert client.get("/ready").status_code == 200

    assert getattr(application.state, INTAKE_RUNTIME_STATE_KEY, None) is None


def test_openapi_contains_all_governed_intake_operations() -> None:
    schema = create_app().openapi()
    operation_ids = {
        operation["operationId"]
        for path, methods in schema["paths"].items()
        if path.startswith("/v1/organizations/") and "/dossiers" in path
        for operation in methods.values()
        if isinstance(operation, dict) and "operationId" in operation
    }
    assert operation_ids == {
        "createDossierV1",
        "listDossiersV1",
        "readDossierV1",
        "updateDossierV1",
        "archiveDossierV1",
        "initializeDocumentUploadV1",
        "completeDocumentUploadV1",
        "downloadDocumentV1",
        "listDocumentsV1",
        "readDocumentV1",
        "archiveDocumentV1",
        "readGovernedEvaluationFormV1",
        "createGovernedEvaluationV1",
    }
