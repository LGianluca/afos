"""Conversation HTTP API. Shares Project authorization and sanitized errors."""

from collections.abc import Callable
from typing import Protocol

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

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
    AttemptRequest,
    ConversationList,
    ConversationRead,
    CreateConversationRequest,
    CreateTurnRequest,
    MessageList,
    MessageRead,
    SaveUserMessageRequest,
    TurnList,
    TurnRead,
)
from app.persistence.errors import PersistenceUnavailableError
from app.services.authentication import AuthenticationService
from app.services.conversation_dossier import (
    ConversationDossierRead,
    ConversationDossierReview,
    ConversationDossierReviewHistory,
    ReviewConversationDossierRequest,
)
from app.services.conversation_dossier_release import (
    ConversationDossierFile,
    ConversationDossierRelease,
    ConversationDossierReleases,
    ConversationDossierReleaseService,
    ReleaseConversationDossierRequest,
)
from app.services.conversation_evaluation import (
    ConversationEvaluationForm,
    ConversationEvaluationHistory,
    ConversationEvaluationRead,
    EvaluateConversationRequest,
)
from app.services.conversation_facts import (
    ChangeConversationFactRequest,
    ConversationFactHistory,
    ConversationFactRevision,
    ConversationFactSheet,
)
from app.services.conversation_orchestrator import ConversationOrchestrator, ConversationTurnService
from app.services.opportunity_research import ResearchReport
from app.services.projects import ProjectValidationError


class ConversationHttpRuntime(Protocol):
    authentication_service: AuthenticationService | None
    service: ConversationTurnService | None
    orchestrator: ConversationOrchestrator | None
    evaluation_service: ConversationDossierReleaseService | None


def _evaluation_actor(runtime, request):
    _, actor = _actor(runtime, request)
    service = getattr(runtime, "evaluation_service", None)
    if service is None:
        raise PersistenceUnavailableError("conversation evaluation unavailable")
    return service, actor


def _responses(success: str, *, created: bool = False):
    responses = _project_responses(success, created=created)
    responses[413] = responses[400] | {"description": "Request body exceeds 1048576 bytes"}
    responses[415] = responses[400] | {"description": "Unsupported media type"}
    return responses


def _public(record, model):
    return model(**{key: getattr(record, key) for key in model.model_fields})


def create_conversation_router(
    runtime_provider: Callable[[Request], ConversationHttpRuntime | None],
) -> APIRouter:
    router = APIRouter(
        prefix="/v1/organizations/{organization_id}/workspaces/{workspace_id}",
        tags=["conversations"],
    )

    @router.get(
        "/conversations/{conversation_id}/evaluation/form",
        operation_id="readConversationEvaluationFormV1",
        response_model=ConversationEvaluationForm,
        responses=_responses("Governed pack and confirmed conversation facts"),
        openapi_extra={"parameters": [{
            "name": "dossier_id", "in": "query", "required": False,
            "schema": {"type": "string", "format": "uuid"},
        }]},
    )
    def evaluation_form(organization_id: str, workspace_id: str, conversation_id: str,
                        request: Request, response: Response):
        try:
            service, actor = _evaluation_actor(runtime_provider(request), request)
            if (any(key != "dossier_id" for key in request.query_params)
                    or len(request.query_params.getlist("dossier_id")) > 1):
                raise ProjectValidationError("invalid dossier selection")
            dossier = request.query_params.get("dossier_id")
            result = service.evaluation_form(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(conversation_id),
                dossier_id=_uuid(dossier) if dossier is not None else None,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.post(
        "/conversations/{conversation_id}/evaluations",
        operation_id="evaluateConversationV1", status_code=201,
        response_model=ConversationEvaluationRead,
        responses=_responses("Internal evaluation snapshot persisted", created=True),
        openapi_extra=_request_body("EvaluateConversationRequest"),
    )
    async def evaluate_conversation(organization_id: str, workspace_id: str, conversation_id: str,
                                    request: Request, response: Response):
        try:
            service, actor = await run_in_threadpool(_evaluation_actor, runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, EvaluateConversationRequest)
            result = await run_in_threadpool(
                service.evaluate_conversation, actor, _uuid(organization_id), _uuid(workspace_id),
                _uuid(conversation_id), payload,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.get(
        "/conversations/{conversation_id}/evaluations",
        operation_id="listConversationEvaluationsV1",
        response_model=ConversationEvaluationHistory,
        responses=_responses("Internal evaluation history, newest first"),
        openapi_extra=_pagination_contract(),
    )
    def evaluations(organization_id: str, workspace_id: str, conversation_id: str,
                    request: Request, response: Response):
        try:
            service, actor = _evaluation_actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_evaluations(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(conversation_id),
                after=cursor, limit=limit,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.get(
        "/conversations/{conversation_id}/evaluations/{evaluation_id}",
        operation_id="readConversationEvaluationV1",
        response_model=ConversationEvaluationRead,
        responses=_responses("Persisted internal evaluation with mapped revisions"),
    )
    def evaluation(organization_id: str, workspace_id: str, conversation_id: str,
                   evaluation_id: str, request: Request, response: Response):
        try:
            service, actor = _evaluation_actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.read_evaluation(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(conversation_id), _uuid(evaluation_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.get(
        "/conversations/{conversation_id}/evaluations/{evaluation_id}/dossier",
        operation_id="readConversationDossierV1", response_model=ConversationDossierRead,
        responses=_responses("Saved internal dossier and current human review"),
    )
    def dossier(organization_id: str, workspace_id: str, conversation_id: str,
                evaluation_id: str, request: Request, response: Response):
        try:
            service, actor = _evaluation_actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.read_dossier(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(conversation_id), _uuid(evaluation_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.post(
        "/conversations/{conversation_id}/evaluations/{evaluation_id}/dossier/reviews",
        operation_id="reviewConversationDossierV1", status_code=201,
        response_model=ConversationDossierReview,
        responses=_responses("Human internal dossier review recorded", created=True),
        openapi_extra=_request_body("ReviewConversationDossierRequest"),
    )
    async def review_dossier(organization_id: str, workspace_id: str, conversation_id: str,
                             evaluation_id: str, request: Request, response: Response):
        try:
            service, actor = await run_in_threadpool(_evaluation_actor, runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, ReviewConversationDossierRequest)
            result = await run_in_threadpool(
                service.review_dossier, actor, _uuid(organization_id), _uuid(workspace_id),
                _uuid(conversation_id), _uuid(evaluation_id), payload,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.get(
        "/conversations/{conversation_id}/evaluations/{evaluation_id}/dossier/reviews",
        operation_id="listConversationDossierReviewsV1",
        response_model=ConversationDossierReviewHistory,
        responses=_responses("Human dossier review history, newest revision first"),
        openapi_extra=_pagination_contract(),
    )
    def dossier_reviews(organization_id: str, workspace_id: str, conversation_id: str,
                        evaluation_id: str, request: Request, response: Response):
        try:
            service, actor = _evaluation_actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_dossier_reviews(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(conversation_id),
                _uuid(evaluation_id), after=cursor, limit=limit,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.post(
        "/conversations/{conversation_id}/evaluations/{evaluation_id}/dossier/releases",
        operation_id="releaseConversationDossierV1", status_code=201,
        response_model=ConversationDossierRelease,
        responses=_responses("Human dossier release and export persisted", created=True),
        openapi_extra=_request_body("ReleaseConversationDossierRequest"),
    )
    async def release_dossier(organization_id: str, workspace_id: str, conversation_id: str,
                              evaluation_id: str, request: Request, response: Response):
        try:
            service, actor = await run_in_threadpool(_evaluation_actor, runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, ReleaseConversationDossierRequest)
            result = await run_in_threadpool(service.release_dossier, actor, _uuid(organization_id),
                                             _uuid(workspace_id), _uuid(conversation_id), _uuid(evaluation_id), payload)
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.get(
        "/conversations/{conversation_id}/evaluations/{evaluation_id}/dossier/releases",
        operation_id="listConversationDossierReleasesV1", response_model=ConversationDossierReleases,
        responses=_responses("Dossier release history and current download availability"),
        openapi_extra=_pagination_contract(),
    )
    def dossier_releases(organization_id: str, workspace_id: str, conversation_id: str,
                         evaluation_id: str, request: Request, response: Response):
        try:
            service, actor = _evaluation_actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_dossier_releases(actor, _uuid(organization_id), _uuid(workspace_id),
                                                   _uuid(conversation_id), _uuid(evaluation_id), after=cursor, limit=limit)
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.get(
        "/conversations/{conversation_id}/evaluations/{evaluation_id}/dossier/releases/{release_id}/file",
        operation_id="readConversationDossierFileV1", response_model=ConversationDossierFile,
        responses=_responses("Authorized immutable HTML copy with SHA-256"),
    )
    def dossier_file(organization_id: str, workspace_id: str, conversation_id: str,
                     evaluation_id: str, release_id: str, request: Request, response: Response):
        try:
            service, actor = _evaluation_actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.dossier_release_file(actor, _uuid(organization_id), _uuid(workspace_id),
                                                  _uuid(conversation_id), _uuid(evaluation_id), _uuid(release_id))
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.get(
        "/conversations/{conversation_id}/facts",
        operation_id="readConversationFactsV1",
        response_model=ConversationFactSheet,
        responses=_responses("Conversation facts and unconfirmed proposals"),
    )
    def facts(organization_id: str, workspace_id: str, conversation_id: str,
              request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.get_fact_sheet(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(conversation_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.post(
        "/conversations/{conversation_id}/facts/{field_key}/revisions",
        operation_id="changeConversationFactV1", status_code=201,
        response_model=ConversationFactRevision,
        responses=_responses("Human fact revision persisted", created=True),
        openapi_extra=_request_body("ChangeConversationFactRequest"),
    )
    async def change_fact(organization_id: str, workspace_id: str, conversation_id: str,
                          field_key: str, request: Request, response: Response):
        try:
            service, actor = await run_in_threadpool(_actor, runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, ChangeConversationFactRequest)
            result = await run_in_threadpool(
                service.change_fact, actor, _uuid(organization_id), _uuid(workspace_id),
                _uuid(conversation_id), field_key, payload,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.get(
        "/conversations/{conversation_id}/facts/{field_key}/history",
        operation_id="listConversationFactHistoryV1",
        response_model=ConversationFactHistory,
        responses=_responses("Human fact revision history, newest first"),
        openapi_extra=_pagination_contract(),
    )
    def fact_history(organization_id: str, workspace_id: str, conversation_id: str,
                     field_key: str, request: Request, response: Response):
        try:
            service, actor = _actor(runtime_provider(request), request)
            cursor, limit = _pagination(request)
            result = service.list_fact_history(
                actor, _uuid(organization_id), _uuid(workspace_id), _uuid(conversation_id),
                field_key, after=cursor, limit=limit,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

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
            service, actor = await run_in_threadpool(_actor, runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, CreateConversationRequest)
            result = await run_in_threadpool(
                service.create_conversation,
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
            service, actor = await run_in_threadpool(_actor, runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, SaveUserMessageRequest)
            result = await run_in_threadpool(
                service.save_user_message,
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

    @router.post(
        "/conversations/{conversation_id}/turns",
        operation_id="createConversationTurnV1",
        status_code=201,
        response_model=TurnRead,
        responses=_responses("User message and turn persisted", created=True),
        openapi_extra=_request_body("CreateTurnRequest"),
    )
    async def create_turn(
        organization_id: str,
        workspace_id: str,
        conversation_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = await run_in_threadpool(_actor, runtime_provider(request), request)
            _reject_query_parameters(request)
            payload = await _payload(request, CreateTurnRequest)
            result = await run_in_threadpool(
                service.create_turn,
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(conversation_id),
                payload.idempotency_key,
                payload.content,
                payload.intent,
                payload.research_report_turn_id,
                payload.research_opportunity_index,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _public(result, TurnRead)

    @router.get(
        "/conversations/{conversation_id}/turns",
        operation_id="listConversationTurnsV1",
        response_model=TurnList,
        responses=_responses("Recoverable turns, newest first"),
        openapi_extra=_pagination_contract(),
    )
    def turns(
        organization_id: str,
        workspace_id: str,
        conversation_id: str,
        request: Request,
        response: Response,
    ):
        try:
            runtime = runtime_provider(request)
            service, actor = _actor(runtime, request)
            cursor, limit = _pagination(request)
            page = service.list_turns(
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
        orchestrator = getattr(runtime, "orchestrator", None)
        chat_budget = bool(orchestrator and orchestrator.budget_blocked("conversation"))
        research_budget = bool(orchestrator and orchestrator.budget_blocked("opportunity_research"))
        return TurnList(
            items=tuple(_public(r, TurnRead) for r in page.items),
            next_cursor=page.next_cursor,
            generation_available=bool(orchestrator and orchestrator.provider and not chat_budget),
            research_available=bool(
                orchestrator and orchestrator.research_runner and not research_budget
            ),
            generation_blocked_by_budget=chat_budget,
            research_blocked_by_budget=research_budget,
        )

    @router.get(
        "/conversations/{conversation_id}/turns/{turn_id}/report",
        operation_id="readOpportunityResearchV1",
        response_model=ResearchReport,
        responses=_responses("Persisted research report; no external calls"),
    )
    def report(
        organization_id: str,
        workspace_id: str,
        conversation_id: str,
        turn_id: str,
        request: Request,
        response: Response,
    ):
        try:
            service, actor = _actor(runtime_provider(request), request)
            _reject_query_parameters(request)
            result = service.get_report(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(conversation_id),
                _uuid(turn_id),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.post(
        "/conversations/{conversation_id}/turns/{turn_id}/attempts",
        operation_id="generateConversationTurnV1",
        response_model=TurnRead,
        responses=_responses("Explicit generation attempt or persisted replay"),
        openapi_extra=_request_body("AttemptRequest"),
    )
    async def attempt(
        organization_id: str,
        workspace_id: str,
        conversation_id: str,
        turn_id: str,
        request: Request,
        response: Response,
    ):
        try:
            runtime = runtime_provider(request)
            service, actor = await run_in_threadpool(_actor, runtime, request)
            _reject_query_parameters(request)
            payload = await _payload(request, AttemptRequest)
            result = await runtime.orchestrator.generate(
                actor,
                _uuid(organization_id),
                _uuid(workspace_id),
                _uuid(conversation_id),
                _uuid(turn_id),
                payload.idempotency_key,
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return _public(result, TurnRead)

    return router
