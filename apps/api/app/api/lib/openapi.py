"""OpenAPI construction shared by the versioned HTTP composition."""

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic.json_schema import models_json_schema

from app.api.v1.schemas.auth import LoginRequest, RegistrationRequest
from app.api.v1.schemas.conversations import (
    AttemptRequest,
    CreateConversationRequest,
    CreateTurnRequest,
    SaveUserMessageRequest,
)
from app.api.v1.schemas.governed_evaluation import GovernedEvaluationRequest
from app.api.v1.schemas.intake import (
    CreateDossierRequest,
    InitializeDocumentUploadRequest,
    UpdateDossierRequest,
)
from app.api.v1.schemas.pre_eligibility import PreEligibilityApiRequest
from app.api.v1.schemas.projects import CreateProjectRequest, UpdateProjectRequest
from app.api.v1.schemas.tenancy import (
    AddOrganizationMemberRequest,
    ChangeOrganizationRoleRequest,
    CreateOrganizationRequest,
    CreateWorkspaceRequest,
    PutWorkspaceMemberRequest,
)
from app.api.v2.schemas.pre_eligibility import GovernedPreEligibilityApiRequest
from app.services.conversation_dossier import ReviewConversationDossierRequest
from app.services.conversation_dossier_release import ReleaseConversationDossierRequest
from app.services.conversation_evaluation import EvaluateConversationRequest
from app.services.conversation_facts import ChangeConversationFactRequest


def build_openapi_schema(application: FastAPI) -> dict[str, object]:
    if application.openapi_schema is not None:
        return application.openapi_schema
    schema = get_openapi(
        title=application.title,
        version=application.version,
        description=application.description,
        routes=application.routes,
    )
    _, generated = models_json_schema(
        [
            (PreEligibilityApiRequest, "validation"),
            (GovernedPreEligibilityApiRequest, "validation"),
            (RegistrationRequest, "validation"),
            (LoginRequest, "validation"),
            (CreateOrganizationRequest, "validation"),
            (AddOrganizationMemberRequest, "validation"),
            (ChangeOrganizationRoleRequest, "validation"),
            (CreateWorkspaceRequest, "validation"),
            (PutWorkspaceMemberRequest, "validation"),
            (CreateProjectRequest, "validation"),
            (CreateConversationRequest, "validation"),
            (CreateTurnRequest, "validation"),
            (ChangeConversationFactRequest, "validation"),
            (EvaluateConversationRequest, "validation"),
            (ReviewConversationDossierRequest, "validation"),
            (ReleaseConversationDossierRequest, "validation"),
            (SaveUserMessageRequest, "validation"),
            (AttemptRequest, "validation"),
            (UpdateProjectRequest, "validation"),
            (CreateDossierRequest, "validation"),
            (UpdateDossierRequest, "validation"),
            (InitializeDocumentUploadRequest, "validation"),
            (GovernedEvaluationRequest, "validation"),
        ],
        ref_template="#/components/schemas/{model}",
    )
    request_schemas = generated.get("$defs")
    if not isinstance(request_schemas, dict):
        raise RuntimeError("request schema generation failed")
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components.update(request_schemas)
    for path, operations in schema.get("paths", {}).items():
        if not path.startswith("/v1/organizations"):
            continue
        for operation in operations.values():
            if isinstance(operation, dict):
                responses = operation.get("responses")
                if isinstance(responses, dict):
                    responses.pop("422", None)
    application.openapi_schema = schema
    return schema


__all__ = ["build_openapi_schema"]
