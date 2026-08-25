"""Version 1 governed Dossier and Document metadata intake router."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.api.lib.errors import SECURITY_HEADERS
from app.api.lib.request import RequestFailure, RequestFailureCode, parse_restricted_json_object
from app.api.v1.errors.auth import AuthApiError, auth_error_response
from app.api.v1.errors.intake import IntakeApiError, intake_error_response
from app.api.v1.routers.auth import SESSION_COOKIE_NAME
from app.api.v1.schemas.intake import (
    CreateDossierRequest,
    DocumentDownloadRead,
    DocumentList,
    DocumentRead,
    DocumentStatusValue,
    DocumentUploadRead,
    DossierList,
    DossierRead,
    DossierStatusValue,
    InitializeDocumentUploadRequest,
    UpdateDossierRequest,
)
from app.persistence.errors import PersistenceUnavailableError
from app.services.authentication import AuthenticationRequiredError, AuthenticationService
from app.services.intake import (
    DocumentRecord,
    DossierRecord,
    IntakeService,
    IntakeValidationError,
)
from app.services.tenancy import Actor


class IntakeHttpRuntime(Protocol):
    authentication_service: AuthenticationService | None
    service: IntakeService | None


IntakeRuntimeProvider = Callable[[Request], IntakeHttpRuntime | None]


def _headers() -> dict[str, object]:
    return {
        "Cache-Control": {
            "description": "Response is not cacheable",
            "schema": {"type": "string", "const": "no-store"},
        },
        "X-Content-Type-Options": {
            "description": "MIME type sniffing is disabled",
            "schema": {"type": "string", "const": "nosniff"},
        },
    }


def _error_contract(model: type, description: str) -> dict[str, object]:
    return {"model": model, "description": description, "headers": _headers()}


def _responses(success: str, *, created: bool = False, no_content: bool = False):
    status = 204 if no_content else 201 if created else 200
    return {
        status: {"description": success, "headers": _headers()},
        400: _error_contract(IntakeApiError, "Invalid request"),
        401: _error_contract(AuthApiError, "Authentication required"),
        403: _error_contract(IntakeApiError, "Authorization denied"),
        404: _error_contract(IntakeApiError, "Resource not found"),
        409: _error_contract(IntakeApiError, "Resource conflict"),
        413: _error_contract(IntakeApiError, "Request too large"),
        415: _error_contract(IntakeApiError, "Unsupported media type"),
        500: _error_contract(IntakeApiError, "Internal intake failure"),
        503: _error_contract(IntakeApiError, "Intake unavailable"),
    }


def _body(schema: str) -> dict[str, object]:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{schema}"}}},
        }
    }


def _pagination_contract() -> dict[str, object]:
    return {
        "parameters": [
            {
                "name": "cursor",
                "in": "query",
                "required": False,
                "schema": {"type": "string", "format": "uuid"},
            },
            {
                "name": "limit",
                "in": "query",
                "required": False,
                "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
            },
        ]
    }


async def _payload(request: Request, model: type):
    text = await parse_restricted_json_object(request)
    try:
        return model.model_validate_json(text, strict=True)
    except Exception:
        raise IntakeValidationError("intake request is invalid") from None


def _uuid(value: str) -> UUID:
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST) from None
    if str(parsed) != value:
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)
    return parsed


def _pagination(request: Request) -> tuple[UUID | None, int]:
    allowed = {"cursor", "limit"}
    if any(key not in allowed for key in request.query_params):
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)
    if any(len(request.query_params.getlist(key)) > 1 for key in allowed):
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)
    cursor_value = request.query_params.get("cursor")
    cursor = None if cursor_value is None else _uuid(cursor_value)
    limit_value = request.query_params.get("limit")
    if limit_value is None:
        return cursor, 50
    if not limit_value.isdecimal() or limit_value.startswith("0"):
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)
    limit = int(limit_value)
    if not 1 <= limit <= 100:
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)
    return cursor, limit


def _no_query(request: Request) -> None:
    if request.query_params:
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)


def _actor(runtime: IntakeHttpRuntime | None, request: Request) -> tuple[IntakeService, Actor]:
    if runtime is None or runtime.authentication_service is None or runtime.service is None:
        raise PersistenceUnavailableError("intake service is unavailable")
    principal = runtime.authentication_service.resolve_current_principal(
        request.cookies.get(SESSION_COOKIE_NAME)
    )
    return runtime.service, Actor(principal.user.user_id, principal.session_id)


def _error(error: Exception) -> JSONResponse:
    return (
        auth_error_response(error)
        if isinstance(error, AuthenticationRequiredError)
        else intake_error_response(error)
    )


def _dossier(value: DossierRecord) -> DossierRead:
    return DossierRead(
        dossier_id=value.dossier_id,
        organization_id=value.organization_id,
        workspace_id=value.workspace_id,
        project_id=value.project_id,
        display_name=value.display_name,
        status=DossierStatusValue(value.status.value),
        created_by_user_id=value.created_by_user_id,
        created_at=value.created_at,
        updated_at=value.updated_at,
    )


def _document(value: DocumentRecord) -> DocumentRead:
    return DocumentRead(
        document_id=value.document_id,
        organization_id=value.organization_id,
        workspace_id=value.workspace_id,
        project_id=value.project_id,
        dossier_id=value.dossier_id,
        display_name=value.display_name,
        media_type=value.media_type,
        byte_size=value.byte_size,
        sha256_digest=value.sha256_digest,
        status=DocumentStatusValue(value.status.value),
        revision=value.revision,
        created_by_user_id=value.created_by_user_id,
        created_at=value.created_at,
        updated_at=value.updated_at,
    )


def create_intake_router(runtime_provider: IntakeRuntimeProvider) -> APIRouter:
    router = APIRouter(
        prefix="/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers",
        tags=["intake"],
    )

    @router.post(
        "",
        operation_id="createDossierV1",
        status_code=201,
        response_model=DossierRead,
        responses=_responses("Dossier created", created=True),
        openapi_extra=_body("CreateDossierRequest"),
    )
    async def create_dossier(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            payload = await _payload(request, CreateDossierRequest)
            result = service.create_dossier(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                payload.display_name,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _dossier(result)

    @router.get(
        "",
        operation_id="listDossiersV1",
        response_model=DossierList,
        responses=_responses("Accessible Dossiers"),
        openapi_extra=_pagination_contract(),
    )
    def list_dossiers(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            page = service.list_dossiers(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                after=cursor,
                limit=limit,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return DossierList(
            items=tuple(_dossier(item) for item in page.items),
            next_cursor=page.next_cursor,
        )

    @router.get(
        "/{dossier_id}",
        operation_id="readDossierV1",
        response_model=DossierRead,
        responses=_responses("Accessible Dossier"),
    )
    def read_dossier(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        dossier_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            result = service.get_dossier(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                _uuid(dossier_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _dossier(result)

    @router.patch(
        "/{dossier_id}",
        operation_id="updateDossierV1",
        response_model=DossierRead,
        responses=_responses("Dossier updated"),
        openapi_extra=_body("UpdateDossierRequest"),
    )
    async def update_dossier(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        dossier_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            payload = await _payload(request, UpdateDossierRequest)
            result = service.rename_dossier(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                _uuid(dossier_id),
                payload.display_name,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _dossier(result)

    @router.delete(
        "/{dossier_id}",
        operation_id="archiveDossierV1",
        status_code=204,
        response_class=Response,
        responses=_responses("Dossier archived", no_content=True),
    )
    def archive_dossier(
        organization_id: str, workspace_id: str, project_id: str, dossier_id: str, request: Request
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            service.archive_dossier(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                _uuid(dossier_id),
            )
        except Exception as error:
            return _error(error)
        return Response(status_code=204, headers=SECURITY_HEADERS)

    @router.post(
        "/{dossier_id}/documents/uploads",
        operation_id="initializeDocumentUploadV1",
        status_code=201,
        response_model=DocumentUploadRead,
        responses=_responses("Document upload initialized", created=True),
        openapi_extra=_body("InitializeDocumentUploadRequest"),
    )
    async def initialize_document_upload(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        dossier_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            payload = await _payload(request, InitializeDocumentUploadRequest)
            result = service.initiate_document_upload(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                _uuid(dossier_id),
                payload.display_name,
                payload.media_type,
                payload.byte_size,
                payload.sha256_digest,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return DocumentUploadRead(
            document=_document(result.document), upload_url=result.upload_url,
            upload_method=result.upload_method, upload_headers=result.upload_headers,
            upload_expires_at=result.upload_expires_at,
        )

    @router.post(
        "/{dossier_id}/documents/uploads/{document_id}/complete",
        operation_id="completeDocumentUploadV1",
        response_model=DocumentRead,
        responses=_responses("Document upload completed"),
    )
    def complete_document_upload(
        organization_id: str, workspace_id: str, project_id: str, dossier_id: str,
        document_id: str, request: Request, response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            result = service.complete_document_upload(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(project_id),
                _uuid(dossier_id), _uuid(document_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _document(result)

    @router.get(
        "/{dossier_id}/documents",
        operation_id="listDocumentsV1",
        response_model=DocumentList,
        responses=_responses("Accessible Documents"),
        openapi_extra=_pagination_contract(),
    )
    def list_documents(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        dossier_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            page = service.list_documents(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                _uuid(dossier_id),
                after=cursor,
                limit=limit,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return DocumentList(
            items=tuple(_document(item) for item in page.items),
            next_cursor=page.next_cursor,
        )

    @router.get(
        "/{dossier_id}/documents/{document_id}",
        operation_id="readDocumentV1",
        response_model=DocumentRead,
        responses=_responses("Accessible Document"),
    )
    def read_document(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        dossier_id: str,
        document_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            result = service.get_document(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                _uuid(dossier_id),
                _uuid(document_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _document(result)

    @router.get(
        "/{dossier_id}/documents/{document_id}/download",
        operation_id="downloadDocumentV1",
        response_model=DocumentDownloadRead,
        responses=_responses("Document download authorized"),
    )
    def download_document(
        organization_id: str, workspace_id: str, project_id: str, dossier_id: str,
        document_id: str, request: Request, response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            result = service.download_document(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(project_id),
                _uuid(dossier_id), _uuid(document_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return DocumentDownloadRead(
            document=_document(result.document), download_url=result.download_url,
            download_expires_at=result.download_expires_at,
        )

    @router.delete(
        "/{dossier_id}/documents/{document_id}",
        operation_id="archiveDocumentV1",
        status_code=204,
        response_class=Response,
        responses=_responses("Document archived", no_content=True),
    )
    def archive_document(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        dossier_id: str,
        document_id: str,
        request: Request,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _no_query(request)
            service.archive_document(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                _uuid(dossier_id),
                _uuid(document_id),
            )
        except Exception as error:
            return _error(error)
        return Response(status_code=204, headers=SECURITY_HEADERS)

    return router
