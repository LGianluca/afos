"""Conversation HTTP API. Shares Project authorization and sanitized errors."""

from collections.abc import Callable
from typing import Protocol

from fastapi import APIRouter, Request, Response

from app.api.lib.errors import SECURITY_HEADERS
from app.api.v1.routers.projects import (
    _actor,
    _error,
    _pagination,
    _pagination_contract,
    _payload,
    _reject_query_parameters,
    _request_body,
    _uuid,
)
from app.api.v1.routers.projects import (
    _responses as _project_responses,
)
from app.api.v1.schemas.conversations import (
    ConversationList,
    ConversationRead,
    CreateConversationRequest,
    MessageList,
    MessageRead,
    SaveUserMessageRequest,
)
from app.services.authentication import AuthenticationService
from app.services.conversations import ConversationService


class ConversationHttpRuntime(Protocol):
    authentication_service: AuthenticationService | None
    service: ConversationService | None


def _responses(success: str, *, created: bool = False):
    responses = _project_responses(success, created=created)
    responses[413] = responses[400] | {"description": "Request body exceeds 1048576 bytes"}
    responses[415] = responses[400] | {"description": "Unsupported media type"}
    return responses


def _public(record, model):
    return model(**{key: getattr(record, key) for key in model.model_fields if key != "role"})


def create_conversation_router(
    runtime_provider: Callable[[Request], ConversationHttpRuntime | None],
) -> APIRouter:
    router = APIRouter(
        prefix="/v1/organizations/{organization_id}/workspaces/{workspace_id}",
        tags=["conversations"],
    )

    @router.post(
        "/conversations",
        operation_id="createConversationV1",
        status_code=201,
        response_model=ConversationRead,
        responses=_responses("Conversation persisted", created=True),
        openapi_extra=_request_body("CreateConversationRequest"),
    )
    async def create(organization_id: str, workspace_id: str, request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, CreateConversationRequest)
            result = service.create_conversation(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                payload.idempotency_key,
                payload.project_id,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _public(result, ConversationRead)

    @router.get(
        "/projects/{project_id}/conversations",
        operation_id="listConversationsV1",
        response_model=ConversationList,
        responses=_responses("Project conversations"),
        openapi_extra=_pagination_contract(),
    )
    def listing(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            page = service.list_conversations(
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
        return ConversationList(
            items=tuple(_public(r, ConversationRead) for r in page.items),
            next_cursor=page.next_cursor,
        )

    @router.get(
        "/conversations/{conversation_id}",
        operation_id="readConversationV1",
        response_model=ConversationRead,
        responses=_responses("Persistent conversation"),
    )
    def read(
        organization_id: str,
        workspace_id: str,
        conversation_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.get_conversation(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(conversation_id)
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _public(result, ConversationRead)

    @router.post(
        "/conversations/{conversation_id}/messages",
        operation_id="saveUserMessageV1",
        status_code=201,
        response_model=MessageRead,
        responses=_responses("User message persisted", created=True),
        openapi_extra=_request_body("SaveUserMessageRequest"),
    )
    async def save(
        organization_id: str,
        workspace_id: str,
        conversation_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, SaveUserMessageRequest)
            result = service.save_user_message(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(conversation_id),
                payload.idempotency_key,
                payload.content,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _public(result, MessageRead)

    @router.get(
        "/conversations/{conversation_id}/messages",
        operation_id="listMessagesV1",
        response_model=MessageList,
        responses=_responses("Ordered persistent messages"),
        openapi_extra=_pagination_contract(),
    )
    def messages(
        organization_id: str,
        workspace_id: str,
        conversation_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            page = service.list_messages(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(conversation_id),
                after=cursor,
                limit=limit,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return MessageList(
            items=tuple(_public(r, MessageRead) for r in page.items), next_cursor=page.next_cursor
        )

    return router
