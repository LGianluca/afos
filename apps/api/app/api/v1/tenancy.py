"""Version 1 organization, workspace, and RBAC router."""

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
from app.api.v1.tenancy_errors import TenancyApiError, tenancy_error_response
from app.api.v1.tenancy_schemas import (
    AddOrganizationMemberRequest,
    ChangeOrganizationRoleRequest,
    CreateOrganizationRequest,
    CreateWorkspaceRequest,
    OrganizationList,
    OrganizationMembershipList,
    OrganizationMembershipRead,
    OrganizationRead,
    OrganizationRoleValue,
    PutWorkspaceMemberRequest,
    WorkspaceList,
    WorkspaceMembershipList,
    WorkspaceMembershipRead,
    WorkspaceRead,
    WorkspaceRoleValue,
)
from app.application.authentication import AuthenticationRequiredError, AuthenticationService
from app.application.tenancy import (
    Actor,
    OrganizationMembershipRecord,
    OrganizationRecord,
    OrganizationRole,
    Page,
    TenancyService,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
    WorkspaceRole,
)
from app.persistence.errors import PersistenceUnavailableError


class TenancyHttpRuntime(Protocol):
    authentication_service: AuthenticationService | None
    service: TenancyService | None


TenancyRuntimeProvider = Callable[[Request], TenancyHttpRuntime | None]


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
    result = {
        success_status: {"description": success, "headers": _security_headers()},
        400: _error_contract(TenancyApiError, "Invalid request"),
        401: _error_contract(AuthApiError, "Authentication required"),
        403: _error_contract(TenancyApiError, "Authorization denied"),
        404: _error_contract(TenancyApiError, "Resource not found"),
        409: _error_contract(TenancyApiError, "Resource conflict"),
        500: _error_contract(TenancyApiError, "Internal tenancy failure"),
        503: _error_contract(TenancyApiError, "Tenancy unavailable"),
    }
    return result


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
        from app.application.tenancy import TenancyValidationError

        raise TenancyValidationError("tenancy request is invalid") from None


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


def _actor(runtime: TenancyHttpRuntime | None, request: Request) -> tuple[TenancyService, Actor]:
    if runtime is None or runtime.authentication_service is None or runtime.service is None:
        raise PersistenceUnavailableError("tenancy service is unavailable")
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
    return tenancy_error_response(error)


def _organization(value: OrganizationRecord) -> OrganizationRead:
    return OrganizationRead(
        organization_id=value.organization_id,
        display_name=value.display_name,
        status=value.status.value,
        created_at=value.created_at,
        updated_at=value.updated_at,
    )


def _organization_membership(value: OrganizationMembershipRecord) -> OrganizationMembershipRead:
    return OrganizationMembershipRead(
        organization_id=value.organization_id,
        user_id=value.user_id,
        role=OrganizationRoleValue(value.role.value),
        created_at=value.created_at,
    )


def _workspace(value: WorkspaceRecord) -> WorkspaceRead:
    return WorkspaceRead(
        workspace_id=value.workspace_id,
        organization_id=value.organization_id,
        display_name=value.display_name,
        status=value.status.value,
        created_at=value.created_at,
        updated_at=value.updated_at,
    )


def _workspace_membership(value: WorkspaceMembershipRecord) -> WorkspaceMembershipRead:
    return WorkspaceMembershipRead(
        organization_id=value.organization_id,
        workspace_id=value.workspace_id,
        user_id=value.user_id,
        role=WorkspaceRoleValue(value.role.value),
        created_at=value.created_at,
    )


def _organization_page(page: Page[OrganizationRecord]) -> OrganizationList:
    return OrganizationList(
        items=tuple(_organization(item) for item in page.items),
        next_cursor=page.next_cursor,
    )


def _organization_membership_page(
    page: Page[OrganizationMembershipRecord],
) -> OrganizationMembershipList:
    return OrganizationMembershipList(
        items=tuple(_organization_membership(item) for item in page.items),
        next_cursor=page.next_cursor,
    )


def _workspace_page(page: Page[WorkspaceRecord]) -> WorkspaceList:
    return WorkspaceList(
        items=tuple(_workspace(item) for item in page.items),
        next_cursor=page.next_cursor,
    )


def _workspace_membership_page(
    page: Page[WorkspaceMembershipRecord],
) -> WorkspaceMembershipList:
    return WorkspaceMembershipList(
        items=tuple(_workspace_membership(item) for item in page.items),
        next_cursor=page.next_cursor,
    )


def create_tenancy_router(runtime_provider: TenancyRuntimeProvider) -> APIRouter:
    router = APIRouter(prefix="/v1/organizations", tags=["tenancy"])

    @router.post(
        "",
        operation_id="createOrganizationV1",
        status_code=201,
        response_model=OrganizationRead,
        responses=_responses("Organization created", created=True),
        openapi_extra=_request_body("CreateOrganizationRequest"),
    )
    async def create_organization(request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, CreateOrganizationRequest)
            result = service.create_organization(actor, payload.display_name)
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _organization(result)

    @router.get(
        "",
        operation_id="listOrganizationsV1",
        response_model=OrganizationList,
        responses=_responses("Accessible organizations"),
        openapi_extra=_pagination_contract(),
    )
    def list_organizations(request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_organizations(actor, after=cursor, limit=limit)
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _organization_page(result)

    @router.get(
        "/{organization_id}",
        operation_id="readOrganizationV1",
        response_model=OrganizationRead,
        responses=_responses("Accessible organization"),
    )
    def read_organization(organization_id: str, request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.get_organization(actor, _uuid(organization_id))
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _organization(result)

    @router.get(
        "/{organization_id}/members",
        operation_id="listOrganizationMembersV1",
        response_model=OrganizationMembershipList,
        responses=_responses("Organization members"),
        openapi_extra=_pagination_contract(),
    )
    def list_organization_members(organization_id: str, request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_organization_members(
                actor, _uuid(organization_id), after=cursor, limit=limit
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _organization_membership_page(result)

    @router.post(
        "/{organization_id}/members",
        operation_id="addOrganizationMemberV1",
        status_code=201,
        response_model=OrganizationMembershipRead,
        responses=_responses("Organization member added", created=True),
        openapi_extra=_request_body("AddOrganizationMemberRequest"),
    )
    async def add_organization_member(organization_id: str, request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, AddOrganizationMemberRequest)
            result = service.add_organization_member(
                actor,
                _uuid(organization_id),
                payload.user_id,
                OrganizationRole(payload.role.value),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _organization_membership(result)

    @router.patch(
        "/{organization_id}/members/{user_id}",
        operation_id="changeOrganizationRoleV1",
        response_model=OrganizationMembershipRead,
        responses=_responses("Organization role changed"),
        openapi_extra=_request_body("ChangeOrganizationRoleRequest"),
    )
    async def change_organization_role(
        organization_id: str, user_id: str, request: Request, response: Response
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, ChangeOrganizationRoleRequest)
            result = service.change_organization_role(
                actor,
                _uuid(organization_id),
                _uuid(user_id),
                OrganizationRole(payload.role.value),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _organization_membership(result)

    @router.delete(
        "/{organization_id}/members/{user_id}",
        operation_id="removeOrganizationMemberV1",
        status_code=204,
        response_class=Response,
        responses=_responses("Organization member removed", no_content=True),
    )
    def remove_organization_member(organization_id: str, user_id: str, request: Request):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            service.remove_organization_member(actor, _uuid(organization_id), _uuid(user_id))
        except Exception as error:
            return _error(error)
        return Response(status_code=204, headers=SECURITY_HEADERS)

    @router.post(
        "/{organization_id}/workspaces",
        operation_id="createWorkspaceV1",
        status_code=201,
        response_model=WorkspaceRead,
        responses=_responses("Workspace created", created=True),
        openapi_extra=_request_body("CreateWorkspaceRequest"),
    )
    async def create_workspace(organization_id: str, request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, CreateWorkspaceRequest)
            result = service.create_workspace(actor, _uuid(organization_id), payload.display_name)
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _workspace(result)

    @router.get(
        "/{organization_id}/workspaces",
        operation_id="listWorkspacesV1",
        response_model=WorkspaceList,
        responses=_responses("Accessible workspaces"),
        openapi_extra=_pagination_contract(),
    )
    def list_workspaces(organization_id: str, request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_workspaces(
                actor, _uuid(organization_id), after=cursor, limit=limit
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _workspace_page(result)

    @router.get(
        "/{organization_id}/workspaces/{workspace_id}",
        operation_id="readWorkspaceV1",
        response_model=WorkspaceRead,
        responses=_responses("Accessible workspace"),
    )
    def read_workspace(
        organization_id: str, workspace_id: str, request: Request, response: Response
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.get_workspace(actor, _uuid(organization_id), _uuid(workspace_id))
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _workspace(result)

    @router.get(
        "/{organization_id}/workspaces/{workspace_id}/members",
        operation_id="listWorkspaceMembersV1",
        response_model=WorkspaceMembershipList,
        responses=_responses("Workspace members"),
        openapi_extra=_pagination_contract(),
    )
    def list_workspace_members(
        organization_id: str, workspace_id: str, request: Request, response: Response
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_workspace_members(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                after=cursor,
                limit=limit,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _workspace_membership_page(result)

    @router.put(
        "/{organization_id}/workspaces/{workspace_id}/members/{user_id}",
        operation_id="putWorkspaceMemberV1",
        response_model=WorkspaceMembershipRead,
        responses=_responses("Workspace member assigned"),
        openapi_extra=_request_body("PutWorkspaceMemberRequest"),
    )
    async def put_workspace_member(
        organization_id: str,
        workspace_id: str,
        user_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, PutWorkspaceMemberRequest)
            result = service.put_workspace_member(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(user_id),
                WorkspaceRole(payload.role.value),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _workspace_membership(result)

    @router.delete(
        "/{organization_id}/workspaces/{workspace_id}/members/{user_id}",
        operation_id="removeWorkspaceMemberV1",
        status_code=204,
        response_class=Response,
        responses=_responses("Workspace member removed", no_content=True),
    )
    def remove_workspace_member(
        organization_id: str, workspace_id: str, user_id: str, request: Request
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            service.remove_workspace_member(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(user_id)
            )
        except Exception as error:
            return _error(error)
        return Response(status_code=204, headers=SECURITY_HEADERS)

    return router


__all__ = ["TenancyHttpRuntime", "create_tenancy_router"]
