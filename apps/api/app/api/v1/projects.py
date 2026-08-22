"""Version 1 Project HTTP router."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.api.shared.errors import SECURITY_HEADERS
from app.api.shared.request import RequestFailure, RequestFailureCode, parse_restricted_json_object
from app.api.v1.auth import SESSION_COOKIE_NAME
from app.api.v1.auth_errors import AuthApiError, auth_error_response
from app.api.v1.project_errors import ProjectApiError, project_error_response
from app.api.v1.project_schemas import (
    CreateProjectRequest,
    ProjectList,
    ProjectRead,
    ProjectStatusValue,
    UpdateProjectRequest,
)
from app.application.authentication import AuthenticationRequiredError, AuthenticationService
from app.application.projects import ProjectPage, ProjectRecord, ProjectService
from app.application.tenancy import Actor
from app.persistence.errors import PersistenceUnavailableError


class ProjectHttpRuntime(Protocol):
    authentication_service: AuthenticationService | None
    service: ProjectService | None


ProjectRuntimeProvider = Callable[[Request], ProjectHttpRuntime | None]


def _security_headers() -> dict[str, object]:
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
    return {"model": model, "description": description, "headers": _security_headers()}


def _responses(success: str, *, created: bool = False, no_content: bool = False):
    success_status = 204 if no_content else 201 if created else 200
    return {
        success_status: {"description": success, "headers": _security_headers()},
        400: _error_contract(ProjectApiError, "Invalid request"),
        401: _error_contract(AuthApiError, "Authentication required"),
        403: _error_contract(ProjectApiError, "Authorization denied"),
        404: _error_contract(ProjectApiError, "Resource not found"),
        409: _error_contract(ProjectApiError, "Resource conflict"),
        500: _error_contract(ProjectApiError, "Internal Project failure"),
        503: _error_contract(ProjectApiError, "Project unavailable"),
    }


def _request_body(schema_name: str) -> dict[str, object]:
    return {
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": {"$ref": f"#/components/schemas/{schema_name}"}}
            },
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
        from app.application.projects import ProjectValidationError

        raise ProjectValidationError("project request is invalid") from None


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


def _reject_query_parameters(request: Request) -> None:
    if request.query_params:
        raise RequestFailure(RequestFailureCode.INVALID_REQUEST)


def _actor(runtime: ProjectHttpRuntime | None, request: Request) -> tuple[ProjectService, Actor]:
    if runtime is None or runtime.authentication_service is None or runtime.service is None:
        raise PersistenceUnavailableError("project service is unavailable")
    principal = runtime.authentication_service.resolve_current_principal(
        request.cookies.get(SESSION_COOKIE_NAME)
    )
    return runtime.service, Actor(
        user_id=principal.user.user_id,
        session_id=principal.session_id,
    )


def _error(error: Exception) -> JSONResponse:
    if isinstance(error, AuthenticationRequiredError):
        return auth_error_response(error)
    return project_error_response(error)


def _project(value: ProjectRecord) -> ProjectRead:
    return ProjectRead(
        project_id=value.project_id,
        organization_id=value.organization_id,
        workspace_id=value.workspace_id,
        display_name=value.display_name,
        status=ProjectStatusValue(value.status.value),
        created_by_user_id=value.created_by_user_id,
        created_at=value.created_at,
        updated_at=value.updated_at,
    )


def _project_page(page: ProjectPage[ProjectRecord]) -> ProjectList:
    return ProjectList(
        items=tuple(_project(item) for item in page.items), next_cursor=page.next_cursor
    )


def create_project_router(runtime_provider: ProjectRuntimeProvider) -> APIRouter:
    router = APIRouter(
        prefix="/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects",
        tags=["projects"],
    )

    @router.post(
        "",
        operation_id="createProjectV1",
        status_code=201,
        response_model=ProjectRead,
        responses=_responses("Project created", created=True),
        openapi_extra=_request_body("CreateProjectRequest"),
    )
    async def create_project(
        organization_id: str, workspace_id: str, request: Request, response: Response
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, CreateProjectRequest)
            result = service.create_project(
                actor, _uuid(organization_id), _uuid(workspace_id), payload.display_name
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _project(result)

    @router.get(
        "",
        operation_id="listProjectsV1",
        response_model=ProjectList,
        responses=_responses("Accessible Projects"),
        openapi_extra=_pagination_contract(),
    )
    def list_projects(
        organization_id: str, workspace_id: str, request: Request, response: Response
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_projects(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                after=cursor,
                limit=limit,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _project_page(result)

    @router.get(
        "/{project_id}",
        operation_id="readProjectV1",
        response_model=ProjectRead,
        responses=_responses("Accessible Project"),
    )
    def read_project(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.get_project(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _project(result)

    @router.patch(
        "/{project_id}",
        operation_id="updateProjectV1",
        response_model=ProjectRead,
        responses=_responses("Project updated"),
        openapi_extra=_request_body("UpdateProjectRequest"),
    )
    async def update_project(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, UpdateProjectRequest)
            result = service.update_project(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
                payload.display_name,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _project(result)

    @router.delete(
        "/{project_id}",
        operation_id="archiveProjectV1",
        status_code=204,
        response_class=Response,
        responses=_responses("Project archived", no_content=True),
    )
    def archive_project(organization_id: str, workspace_id: str, project_id: str, request: Request):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            service.archive_project(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(project_id),
            )
        except Exception as error:
            return _error(error)
        return Response(status_code=204, headers=SECURITY_HEADERS)

    return router


__all__ = ["ProjectHttpRuntime", "create_project_router"]
