from __future__ import annotations

import hashlib
import json

from app.api.v1.policy import (
    API_VERSION as V1_VERSION,
)
from app.api.v1.policy import (
    COMPATIBILITY_POLICY as V1_POLICY,
)
from app.api.v1.policy import (
    DEPRECATED as V1_DEPRECATED,
)
from app.api.v2.policy import (
    API_VERSION as V2_VERSION,
)
from app.api.v2.policy import (
    COMPATIBILITY_POLICY as V2_POLICY,
)
from app.api.v2.policy import (
    DEPRECATED as V2_DEPRECATED,
)
from app.main import create_app


def _operations() -> list[tuple[str, str, str]]:
    schema = create_app().openapi()
    return sorted(
        (path, method.upper(), operation["operationId"])
        for path, path_item in schema["paths"].items()
        for method, operation in path_item.items()
    )


def test_composition_root_registers_exactly_the_approved_operations() -> None:
    assert _operations() == [
        ("/health", "GET", "health_health_get"),
        ("/v1/auth/login", "POST", "loginAuthenticationV1"),
        ("/v1/auth/logout", "POST", "logoutAuthenticationV1"),
        ("/v1/auth/me", "GET", "readCurrentAuthenticationV1"),
        ("/v1/auth/register", "POST", "registerAuthenticationV1"),
        ("/v1/organizations", "GET", "listOrganizationsV1"),
        ("/v1/organizations", "POST", "createOrganizationV1"),
        ("/v1/organizations/{organization_id}", "GET", "readOrganizationV1"),
        (
            "/v1/organizations/{organization_id}/members",
            "GET",
            "listOrganizationMembersV1",
        ),
        (
            "/v1/organizations/{organization_id}/members",
            "POST",
            "addOrganizationMemberV1",
        ),
        (
            "/v1/organizations/{organization_id}/members/{user_id}",
            "DELETE",
            "removeOrganizationMemberV1",
        ),
        (
            "/v1/organizations/{organization_id}/members/{user_id}",
            "PATCH",
            "changeOrganizationRoleV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces",
            "GET",
            "listWorkspacesV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces",
            "POST",
            "createWorkspaceV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}",
            "GET",
            "readWorkspaceV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations",
            "POST",
            "createConversationV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}",
            "GET",
            "readConversationV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            "GET",
            "listMessagesV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            "POST",
            "saveUserMessageV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/turns",
            "GET",
            "listConversationTurnsV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/turns",
            "POST",
            "createConversationTurnV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/turns/{turn_id}/attempts",
            "POST",
            "generateConversationTurnV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/turns/{turn_id}/report",
            "GET",
            "readOpportunityResearchV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/members",
            "GET",
            "listWorkspaceMembersV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/members/{user_id}",
            "DELETE",
            "removeWorkspaceMemberV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/members/{user_id}",
            "PUT",
            "putWorkspaceMemberV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects",
            "GET",
            "listProjectsV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects",
            "POST",
            "createProjectV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}",
            "DELETE",
            "archiveProjectV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}",
            "GET",
            "readProjectV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}",
            "PATCH",
            "updateProjectV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/conversations",
            "GET",
            "listConversationsV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers",
            "GET",
            "listDossiersV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers",
            "POST",
            "createDossierV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}",
            "DELETE",
            "archiveDossierV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}",
            "GET",
            "readDossierV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}",
            "PATCH",
            "updateDossierV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents",
            "GET",
            "listDocumentsV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/uploads",
            "POST",
            "initializeDocumentUploadV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/uploads/{document_id}/complete",
            "POST",
            "completeDocumentUploadV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/{document_id}",
            "DELETE",
            "archiveDocumentV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/{document_id}",
            "GET",
            "readDocumentV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/{document_id}/download",
            "GET",
            "downloadDocumentV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/governed-evaluation/form",
            "GET",
            "readGovernedEvaluationFormV1",
        ),
        (
            "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/governed-evaluations",
            "POST",
            "createGovernedEvaluationV1",
        ),
        (
            "/v1/pre-eligibility/dossiers",
            "POST",
            "create_pre_eligibility_dossier_v1_pre_eligibility_dossiers_post",
        ),
        (
            "/v2/pre-eligibility/dossiers",
            "POST",
            "create_v2_pre_eligibility_dossiers_post",
        ),
    ]
    pairs = [(path, method) for path, method, _operation_id in _operations()]
    operation_ids = [operation_id for _path, _method, operation_id in _operations()]
    assert len(pairs) == len(set(pairs))
    assert len(operation_ids) == len(set(operation_ids))


def test_openapi_is_stable_across_independent_app_instances() -> None:
    first = create_app().openapi()
    second = create_app().openapi()
    assert first == second
    assert json.dumps(first, sort_keys=True, separators=(",", ":")) == json.dumps(
        second, sort_keys=True, separators=(",", ":")
    )
    assert set(first["paths"]) == {
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/turns/{turn_id}/report",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/turns",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/turns/{turn_id}/attempts",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/conversations",
        "/health",
        "/v1/auth/login",
        "/v1/auth/logout",
        "/v1/auth/me",
        "/v1/auth/register",
        "/v1/organizations",
        "/v1/organizations/{organization_id}",
        "/v1/organizations/{organization_id}/members",
        "/v1/organizations/{organization_id}/members/{user_id}",
        "/v1/organizations/{organization_id}/workspaces",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/members",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/members/{user_id}",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/uploads",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/uploads/{document_id}/complete",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/{document_id}",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/documents/{document_id}/download",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/governed-evaluation/form",
        "/v1/organizations/{organization_id}/workspaces/{workspace_id}/projects/{project_id}/dossiers/{dossier_id}/governed-evaluations",
        "/v1/pre-eligibility/dossiers",
        "/v2/pre-eligibility/dossiers",
    }
    serialized_paths = json.dumps(first["paths"]).lower()
    for excluded in ("password-reset", "email-verification", "oauth", "/v3", "readiness"):
        assert excluded not in serialized_paths


def test_complete_openapi_matches_independently_approved_canonical_baseline() -> None:
    schema = create_app().openapi()
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
    assert len(schema["paths"]) == 33
    assert len(schema["components"]["schemas"]) == 137
    assert len(canonical) == 255185
    assert hashlib.sha256(canonical).hexdigest() == (
        "5876c85afbdfcdff85b70abe71599b64d63c6268f109eb722a32b70468465a8a"
    )


def test_each_version_owns_request_schema_and_compatibility_policy() -> None:
    schema = create_app().openapi()
    v1 = schema["paths"]["/v1/pre-eligibility/dossiers"]["post"]
    v2 = schema["paths"]["/v2/pre-eligibility/dossiers"]["post"]
    assert v1["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PreEligibilityApiRequest"
    }
    assert v2["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/GovernedPreEligibilityApiRequest"
    }

    def references(value: object) -> set[str]:
        found: set[str] = set()
        if isinstance(value, dict):
            reference = value.get("$ref")
            if isinstance(reference, str):
                found.add(reference.rsplit("/", 1)[-1])
            for nested in value.values():
                found.update(references(nested))
        elif isinstance(value, list):
            for nested in value:
                found.update(references(nested))
        return found

    assert "GovernedPreEligibilityApiRequest" not in references(v1)
    assert "PreEligibilityApiRequest" not in references(v2)
    assert (V1_VERSION, V1_POLICY, V1_DEPRECATED) == (
        "v1",
        "frozen-wire-contract",
        True,
    )
    assert (V2_VERSION, V2_POLICY, V2_DEPRECATED) == (
        "v2",
        "frozen-wire-contract",
        False,
    )
