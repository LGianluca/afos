"""Tenant-scoped governed evaluation preparation and command routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.api.lib.errors import SECURITY_HEADERS
from app.api.lib.request import (
    parse_canonical_uuid,
    parse_restricted_json_object,
    require_no_query,
)
from app.api.v1.errors.auth import AuthApiError, auth_error_response
from app.api.v1.errors.governed_evaluation import (
    GovernedEvaluationApiError,
    governed_evaluation_error_response,
)
from app.api.v1.routers.auth import SESSION_COOKIE_NAME
from app.api.v1.schemas.governed_evaluation import (
    GovernedEvaluationFormRead,
    GovernedEvaluationRead,
    GovernedEvaluationRequest,
    GovernedEvidenceRequirementRead,
    GovernedFactBindingRead,
    GovernedFormFieldRead,
)
from app.persistence.errors import PersistenceUnavailableError
from app.services.authentication import AuthenticationRequiredError, AuthenticationService
from app.services.governed_evaluation import (
    EvidenceSubmission,
    FactSubmission,
    GovernedEvaluationResult,
    GovernedEvaluationService,
)
from app.services.tenancy import Actor


class GovernedEvaluationHttpRuntime(Protocol):
    authentication_service: AuthenticationService | None
    service: GovernedEvaluationService | None


GovernedEvaluationRuntimeProvider = Callable[[Request], GovernedEvaluationHttpRuntime | None]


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


def _responses(success: str) -> dict[int, dict[str, object]]:
    result: dict[int, dict[str, object]] = {200: {"description": success, "headers": _headers()}}
    for status, model, description in (
        (400, GovernedEvaluationApiError, "Invalid request"),
        (401, AuthApiError, "Authentication required"),
        (403, GovernedEvaluationApiError, "Authorization denied"),
        (404, GovernedEvaluationApiError, "Resource not found"),
        (409, GovernedEvaluationApiError, "Resource conflict"),
        (413, GovernedEvaluationApiError, "Request too large"),
        (415, GovernedEvaluationApiError, "Unsupported media type"),
        (500, GovernedEvaluationApiError, "Internal evaluation failure"),
        (503, GovernedEvaluationApiError, "Governed evaluation unavailable"),
    ):
        result[status] = {"model": model, "description": description, "headers": _headers()}
    return result


def _actor(
    runtime: GovernedEvaluationHttpRuntime | None, request: Request
) -> tuple[GovernedEvaluationService, Actor]:
    if runtime is None or runtime.authentication_service is None or runtime.service is None:
        raise PersistenceUnavailableError("governed evaluation is unavailable")
    principal = runtime.authentication_service.resolve_current_principal(
        request.cookies.get(SESSION_COOKIE_NAME)
    )
    return runtime.service, Actor(principal.user.user_id, principal.session_id)


def _error(error: Exception) -> JSONResponse:
    if isinstance(error, AuthenticationRequiredError):
        return auth_error_response(error)
    return governed_evaluation_error_response(error)


def _public_result(result: GovernedEvaluationResult) -> GovernedEvaluationRead:
    """Project the governed outcome through an explicit public-field allowlist."""
    evaluation = result.outcome.evaluation
    if evaluation is None:
        raise RuntimeError("governed evaluation did not complete")
    rule_results = evaluation.runtime_evaluation_report.rule_results
    return GovernedEvaluationRead(
        snapshot_id=result.snapshot.case_id,
        snapshot_sha256=result.snapshot.case_snapshot_sha256,
        measure_id=result.snapshot.measure_id,
        measure_version=result.snapshot.measure_version,
        rule_pack_id=result.snapshot.pack_id,
        rule_pack_version=result.snapshot.pack_version,
        outcome=evaluation.aggregate_state,
        reason_codes=tuple(sorted({item.reason_code for item in rule_results}, key=str)),
        missing_fact_paths=result.snapshot.missing_fact_paths,
    )


def create_governed_evaluation_router(
    runtime_provider: GovernedEvaluationRuntimeProvider,
) -> APIRouter:
    router = APIRouter(
        prefix=(
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}"
            "/projects/{project_id}/dossiers/{dossier_id}"
        ),
        tags=["governed-evaluation"],
    )

    @router.get(
        "/governed-evaluation/form",
        operation_id="readGovernedEvaluationFormV1",
        response_model=GovernedEvaluationFormRead,
        responses=_responses("Authoritative governed evaluation form"),
    )
    def read_form(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        dossier_id: str,
        request: Request,
        response: Response,
    ):
        try:
            require_no_query(request)
            service, actor = _actor(runtime_provider(request), request)
            form = service.get_form(
                actor,
                parse_canonical_uuid(organization_id),
                parse_canonical_uuid(workspace_id),
                parse_canonical_uuid(project_id),
                parse_canonical_uuid(dossier_id),
            )
            result = GovernedEvaluationFormRead(
                measure_id=form.measure_id,
                measure_version=form.measure_version,
                rule_pack_id=form.rule_pack_id,
                rule_pack_version=form.rule_pack_version,
                fields=tuple(
                    GovernedFormFieldRead(
                        fact_id=item.fact_id,
                        value_type=item.value_type,
                        bindings=tuple(
                            GovernedFactBindingRead(
                                role=binding.role,
                                operator=binding.operator,
                                expected=binding.expected,
                                evidence_mode=binding.evidence_mode,
                                evidence_requirements=tuple(
                                    GovernedEvidenceRequirementRead(
                                        source_type=requirement.source_type,
                                        extraction_method=requirement.extraction_method,
                                    )
                                    for requirement in binding.evidence_requirements
                                ),
                            )
                            for binding in item.bindings
                        ),
                    )
                    for item in form.fields
                ),
            )
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return result

    @router.post(
        "/governed-evaluations",
        operation_id="createGovernedEvaluationV1",
        response_model=GovernedEvaluationRead,
        responses=_responses("Governed evaluation completed"),
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/GovernedEvaluationRequest"}
                    }
                },
            }
        },
    )
    async def create_evaluation(
        organization_id: str,
        workspace_id: str,
        project_id: str,
        dossier_id: str,
        request: Request,
        response: Response,
    ):
        try:
            require_no_query(request)
            text = await parse_restricted_json_object(request)
            try:
                payload = GovernedEvaluationRequest.model_validate_json(text, strict=True)
            except Exception:
                from app.services.governed_evaluation import GovernedEvaluationValidationError

                raise GovernedEvaluationValidationError(
                    "governed evaluation request is invalid"
                ) from None
            service, actor = _actor(runtime_provider(request), request)
            result = service.evaluate(
                actor,
                parse_canonical_uuid(organization_id),
                parse_canonical_uuid(workspace_id),
                parse_canonical_uuid(project_id),
                parse_canonical_uuid(dossier_id),
                tuple(
                    FactSubmission(
                        fact_id=item.fact_id,
                        value=item.value,
                        evidence=(
                            None
                            if item.evidence is None
                            else EvidenceSubmission(
                                document_id=parse_canonical_uuid(item.evidence.document_id),
                                page=item.evidence.page,
                            )
                        ),
                    )
                    for item in payload.facts
                ),
            )
            output = _public_result(result)
        except Exception as error:
            return _error(error)
        response.headers.update(SECURITY_HEADERS)
        return output

    return router


__all__ = ["create_governed_evaluation_router"]
