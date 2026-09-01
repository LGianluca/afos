from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import Body, FastAPI
from fastapi.testclient import TestClient

from app.api.lib.auth_config import (
    AuthenticationConfigurationError,
    authentication_settings_from_env,
)
from app.api.lib.deployment_config import (
    DeploymentConfigurationError,
    RequestSizeLimitMiddleware,
    deployment_settings_from_env,
)


def test_local_deployment_has_bounded_defaults_and_exact_origins() -> None:
    settings = deployment_settings_from_env({"AFOS_ENV": "local"})

    assert settings.allowed_origins == ("http://localhost:3000", "http://127.0.0.1:3000")
    assert "*" not in settings.trusted_hosts
    assert settings.api_docs_enabled is True
    assert settings.max_upload_bytes == 1_048_576


def test_alpha_requires_explicit_host_and_origin_policy() -> None:
    with pytest.raises(DeploymentConfigurationError):
        deployment_settings_from_env({"AFOS_ENV": "alpha"})

    settings = deployment_settings_from_env(
        {
            "AFOS_ENV": "alpha",
            "AFOS_ALLOWED_ORIGINS": "https://alpha.example.com",
            "AFOS_TRUSTED_HOSTS": "alpha.example.com",
            "AFOS_API_DOCS_ENABLED": "false",
            "AFOS_MAX_UPLOAD_BYTES": "10485760",
        }
    )
    assert settings.api_docs_enabled is False
    assert settings.trusted_hosts == ("alpha.example.com",)


def test_origins_reject_paths_credentials_and_wildcards() -> None:
    for origin in (
        "*",
        "https://example.com/path",
        "https://user:password@example.com",
    ):
        with pytest.raises(DeploymentConfigurationError):
            deployment_settings_from_env(
                {
                    "AFOS_ENV": "alpha",
                    "AFOS_ALLOWED_ORIGINS": origin,
                    "AFOS_TRUSTED_HOSTS": "alpha.example.com",
                }
            )


def test_secure_session_cookie_is_mandatory_outside_local() -> None:
    with pytest.raises(AuthenticationConfigurationError):
        authentication_settings_from_env(
            {"AFOS_ENV": "alpha", "AFOS_SESSION_COOKIE_SECURE": "false"}
        )
    assert authentication_settings_from_env({"AFOS_ENV": "alpha"}).cookie_secure is True


def test_internal_authorized_email_allowlist_is_canonicalized_and_validated() -> None:
    settings = authentication_settings_from_env(
        {
            "AFOS_ENV": "alpha",
            "AFOS_INTERNAL_AUTHORIZED_EMAILS": " Alice@Example.com,alice@example.com ",
        }
    )
    assert settings.authorized_emails == frozenset({"alice@example.com"})
    with pytest.raises(AuthenticationConfigurationError):
        authentication_settings_from_env(
            {"AFOS_INTERNAL_AUTHORIZED_EMAILS": "not-an-email"}
        )


def test_external_deployment_templates_cover_compose_requirements() -> None:
    repository_root = Path(__file__).resolve().parents[3]
    required = {
        "AFOS_ACME_EMAIL",
        "AFOS_ALLOWED_ORIGINS",
        "AFOS_ALPHA_DOMAIN",
        "AFOS_API_DOCS_ENABLED",
        "AFOS_BOOTSTRAP_ADMIN_DISPLAY_NAME",
        "AFOS_BOOTSTRAP_ADMIN_EMAIL",
        "AFOS_BOOTSTRAP_ADMIN_PASSWORD_FILE",
        "AFOS_BOOTSTRAP_ORGANIZATION_NAME",
        "AFOS_BOOTSTRAP_WORKSPACE_NAME",
        "AFOS_DOCUMENT_STORAGE_BUCKET",
        "AFOS_ENV",
        "AFOS_EXPECTED_ALEMBIC_REVISION",
        "AFOS_MIGRATION_DATABASE_URL_FILE",
        "AFOS_OBJECT_STORAGE_ACCESS_KEY_FILE",
        "AFOS_OBJECT_STORAGE_SECRET_KEY_FILE",
        "AFOS_POSTGRES_ADMIN_PASSWORD_FILE",
        "AFOS_POSTGRES_ADMIN_USER",
        "AFOS_POSTGRES_DB",
        "AFOS_POSTGRES_MIGRATION_PASSWORD_FILE",
        "AFOS_POSTGRES_RUNTIME_PASSWORD_FILE",
        "AFOS_RULE_PACK_APPROVAL_ARTIFACTS_PATH",
        "AFOS_RULE_PACK_REGISTRY_ARTIFACTS_PATH",
        "AFOS_RULE_PACK_RELEASE_ARTIFACTS_PATH",
        "AFOS_RUNTIME_DATABASE_URL_FILE",
        "AFOS_SESSION_COOKIE_SECURE",
        "AFOS_TRUSTED_HOSTS",
    }

    for name in ("alpha.env.example", "production.env.example"):
        template = repository_root / "infra" / "config" / name
        keys = {
            line.split("=", 1)[0]
            for line in template.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#") and "=" in line
        }
        assert required <= keys, f"{name} is missing: {sorted(required - keys)}"


def test_request_size_limit_rejects_oversized_declared_requests() -> None:
    application = FastAPI()
    application.add_middleware(RequestSizeLimitMiddleware, max_bytes=3)

    @application.post("/")
    async def receive_payload(payload: bytes = Body(...)) -> dict[str, int]:
        return {"size": len(payload)}

    client = TestClient(application)
    assert client.post("/", content=b"abc").json() == {"size": 3}
    response = client.post("/", content=b"abcd")
    assert response.status_code == 413
    assert response.json() == {"status": "request_too_large"}
