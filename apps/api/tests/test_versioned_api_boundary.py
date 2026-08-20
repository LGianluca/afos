from __future__ import annotations

import hashlib
import json

from app.api.composition import create_app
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
        "/health",
        "/v1/pre-eligibility/dossiers",
        "/v2/pre-eligibility/dossiers",
    }
    serialized_paths = json.dumps(first["paths"]).lower()
    for excluded in ("/auth", "docker", "/v3", "readiness"):
        assert excluded not in serialized_paths


def test_complete_openapi_matches_independently_approved_canonical_baseline() -> None:
    schema = create_app().openapi()
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
    assert len(schema["paths"]) == 3
    assert len(schema["components"]["schemas"]) == 61
    assert len(canonical) == 57_901
    assert hashlib.sha256(canonical).hexdigest() == (
        "fbacbcf01294ff4eef9cb4ec986bdd83f440a5cb3bcbccdf069e511fb8f71427"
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
