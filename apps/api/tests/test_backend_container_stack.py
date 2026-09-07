from __future__ import annotations

import tomllib
from pathlib import Path

import yaml
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
COMPOSE_PATH = REPOSITORY_ROOT / "infra" / "compose.yaml"
DOCKERFILE_PATH = REPOSITORY_ROOT / "infra" / "Dockerfile"
ENV_EXAMPLE_PATH = REPOSITORY_ROOT / "infra" / ".env.example"
PYPROJECT_PATH = REPOSITORY_ROOT / "apps" / "api" / "pyproject.toml"
RUNTIME_LOCK_PATH = REPOSITORY_ROOT / "apps" / "api" / "requirements-runtime.lock"


def _compose() -> dict[str, object]:
    return yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))


def test_compose_has_reproducible_alpha_stack() -> None:
    compose = _compose()
    services = compose["services"]
    assert set(services) == {
        "postgres", "migrations", "registry-bootstrap", "tenant-bootstrap",
        "object-storage", "object-storage-bootstrap", "api", "web",
    }
    assert services["postgres"]["image"] == "postgres:16.14-alpine3.22"
    assert services["postgres"]["ports"][0].startswith("127.0.0.1:")
    assert "afos-postgres-data:/var/lib/postgresql/data" in services["postgres"]["volumes"]
    assert "./infra/postgres-init:/docker-entrypoint-initdb.d:ro" in services["postgres"]["volumes"]
    assert services["postgres"]["healthcheck"]["test"] == [
        "CMD-SHELL",
        "pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB",
    ]
    assert set(compose["volumes"]) == {
        "afos-postgres-data", "afos-rule-pack-registry", "afos-object-storage",
    }
    environment = services["postgres"]["environment"]
    for variable in ("POSTGRES_DB", "POSTGRES_USER"):
        assert ":?" in environment[variable]
    assert environment["POSTGRES_PASSWORD_FILE"] == "/run/afos-secrets/postgres_admin_password"


def test_database_url_is_explicit_fail_closed_and_special_character_safe() -> None:
    services = _compose()["services"]
    assert services["migrations"]["environment"] == {
        "AFOS_DATABASE_URL_FILE": "/run/secrets/postgres_migration_database_url",
        "AFOS_EXPECTED_ALEMBIC_REVISION": (
            "${AFOS_EXPECTED_ALEMBIC_REVISION:?AFOS_EXPECTED_ALEMBIC_REVISION is required}"
        ),
    }
    assert services["api"]["environment"] == {
        "AFOS_DATABASE_URL_FILE": "/run/secrets/postgres_runtime_database_url",
        "AFOS_ENV": "${AFOS_ENV:?AFOS_ENV is required}",
        "AFOS_ALLOWED_ORIGINS": "${AFOS_ALLOWED_ORIGINS:?AFOS_ALLOWED_ORIGINS is required}",
        "AFOS_TRUSTED_HOSTS": "${AFOS_TRUSTED_HOSTS:?AFOS_TRUSTED_HOSTS is required},api",
        "AFOS_INTERNAL_AUTHORIZED_EMAILS": (
            "${AFOS_INTERNAL_AUTHORIZED_EMAILS:?AFOS_INTERNAL_AUTHORIZED_EMAILS is required}"
        ),
        "AFOS_API_DOCS_ENABLED": "${AFOS_API_DOCS_ENABLED:?AFOS_API_DOCS_ENABLED is required}",
        "AFOS_MAX_UPLOAD_BYTES": "${AFOS_MAX_UPLOAD_BYTES:?AFOS_MAX_UPLOAD_BYTES is required}",
        "AFOS_SESSION_COOKIE_SECURE": (
            "${AFOS_SESSION_COOKIE_SECURE:?AFOS_SESSION_COOKIE_SECURE is required}"
        ),
        "AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH": (
            "/var/lib/afos-rule-pack-registry/registry.json"
        ),
        "AFOS_DOCUMENT_STORAGE_ENDPOINT": "http://object-storage:9000",
        "AFOS_DOCUMENT_STORAGE_BUCKET": (
            "${AFOS_DOCUMENT_STORAGE_BUCKET:?AFOS_DOCUMENT_STORAGE_BUCKET is required}"
        ),
        "AFOS_DOCUMENT_STORAGE_ACCESS_KEY_ID_FILE": "/run/secrets/object_storage_access_key",
        "AFOS_DOCUMENT_STORAGE_SECRET_ACCESS_KEY_FILE": "/run/secrets/object_storage_secret_key",
        "AFOS_DOCUMENT_STORAGE_REGION": "${AFOS_DOCUMENT_STORAGE_REGION:-us-east-1}",
    }

    configured = dict(
        line.split("=", 1)
        for line in ENV_EXAMPLE_PATH.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    assert configured["AFOS_POSTGRES_ADMIN_PASSWORD_FILE"].startswith("./secrets/")
    assert configured["AFOS_MIGRATION_DATABASE_URL_FILE"].startswith("./secrets/")
    assert configured["AFOS_RUNTIME_DATABASE_URL_FILE"].startswith("./secrets/")
    assert "AFOS_DATABASE_URL=" not in ENV_EXAMPLE_PATH.read_text(encoding="utf-8")
    assert configured["AFOS_SESSION_COOKIE_SECURE"] == "false"
    assert "AFOS_SESSION_COOKIE_SECURE" not in services["migrations"]["environment"]


def test_migration_is_one_shot_and_api_waits_for_success() -> None:
    services = _compose()["services"]
    migrations = services["migrations"]
    api = services["api"]
    assert migrations["command"] == ["python", "-m", "app.cli.migrate"]
    assert migrations["restart"] == "no"
    assert migrations["depends_on"] == {"postgres": {"condition": "service_healthy"}}
    assert api["depends_on"] == {
        "postgres": {"condition": "service_healthy"},
        "migrations": {"condition": "service_completed_successfully"},
        "registry-bootstrap": {"condition": "service_completed_successfully"},
        "tenant-bootstrap": {"condition": "service_completed_successfully"},
        "object-storage": {"condition": "service_healthy"},
        "object-storage-bootstrap": {"condition": "service_completed_successfully"},
    }
    assert migrations["image"] == api["image"]
    assert migrations["build"] == api["build"]
    assert "alembic" not in " ".join(api.get("command", []))


def test_api_healthcheck_and_container_hardening_are_explicit() -> None:
    services = _compose()["services"]
    api = services["api"]
    healthcheck = " ".join(api["healthcheck"]["test"])
    assert "/ready" in healthcheck
    assert "/health" not in healthcheck
    assert api["ports"][0].startswith("127.0.0.1:")
    assert api["init"] is True
    assert api["read_only"] is True
    assert api["security_opt"] == ["no-new-privileges:true"]
    assert api["cap_drop"] == ["ALL"]
    assert api["tmpfs"] == [
        "/run/afos-secrets:rw,noexec,nosuid,size=64k,mode=0700",
        "/tmp:rw,noexec,nosuid,size=16m",
    ]
    assert services["migrations"]["restart"] == "no"
    assert services["migrations"]["read_only"] is True
    assert "profiles" not in api
    assert api["volumes"] == ["afos-rule-pack-registry:/var/lib/afos-rule-pack-registry:ro"]


def test_registry_bootstrap_is_one_shot_isolated_and_writes_only_registry_volume() -> None:
    services = _compose()["services"]
    bootstrap = services["registry-bootstrap"]
    api = services["api"]
    assert bootstrap["restart"] == "no"
    assert bootstrap["image"] == api["image"]
    assert bootstrap["build"] == api["build"]
    assert bootstrap["read_only"] is True
    assert bootstrap["security_opt"] == ["no-new-privileges:true"]
    assert bootstrap["cap_drop"] == ["ALL"]
    assert bootstrap["tmpfs"] == [
        "/run/afos-secrets:rw,noexec,nosuid,size=64k,mode=0700",
        "/tmp:rw,noexec,nosuid,size=16m",
    ]
    mounts = bootstrap["volumes"]
    assert len(mounts) == 4
    assert mounts[0].endswith(":/srv/afos/bootstrap/approval:ro")
    assert mounts[1].endswith(":/srv/afos/bootstrap/release:ro")
    assert mounts[2].endswith(":/srv/afos/bootstrap/registry:ro")
    assert mounts[3] == "afos-rule-pack-registry:/var/lib/afos-rule-pack-registry"
    command = bootstrap["command"]
    assert command[:3] == ["python", "-m", "app.cli.bootstrap_rule_pack_registry"]
    assert "/srv/afos/rule-packs/it/piemonte/voucher-digitalizzazione-pmi-2026" in command
    assert "/srv/afos/bootstrap/registry" in command
    assert "/var/lib/afos-rule-pack-registry/registry.json" in command
    assert "http" not in " ".join(command).lower()
    assert not any(
        item in command
        for item in (
            "--registry-entry-id",
            "--registry-id",
            "--activation-status",
            "--active-from",
            "--active-to",
        )
    )
    env_example = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")
    assert "AFOS_RULE_PACK_REGISTRY_ARTIFACTS_PATH=" in env_example
    assert "AFOS_RULE_PACK_REGISTRY_ENTRY_ID" not in env_example
    assert "AFOS_RULE_PACK_REGISTRY_ID" not in env_example
    assert "AFOS_RULE_PACK_REGISTRY_ACTIVATION_STATUS" not in env_example
    assert "AFOS_RULE_PACK_REGISTRY_ACTIVE_FROM" not in env_example
    assert "AFOS_RULE_PACK_REGISTRY_ACTIVE_TO" not in env_example


def test_runtime_image_is_python_313_non_root_and_has_no_dev_extra() -> None:
    dockerfile = DOCKERFILE_PATH.read_text(encoding="utf-8")
    assert dockerfile.count("FROM python:3.13.7-slim-bookworm") == 2
    assert "COPY . ." not in dockerfile
    assert ".[dev]" not in dockerfile
    assert "USER 10001:10001" in dockerfile
    assert "pytest" not in dockerfile
    assert "ruff" not in dockerfile
    assert "app.main:create_configured_app" in dockerfile
    assert '"--factory"' in dockerfile
    assert "COPY --chown=afos:afos rule-packs ./rule-packs" in dockerfile
    assert "--constraint requirements-runtime.lock" in dockerfile
    assert "WORKDIR /srv/afos" in dockerfile
    assert "apps/api/alembic.ini ./alembic.ini" in dockerfile
    assert "apps/api/alembic ./alembic" in dockerfile
    assert "curl" not in dockerfile
    assert "wget" not in dockerfile
    assert (REPOSITORY_ROOT / ".dockerignore").is_file()
    build = _compose()["services"]["api"]["build"]
    assert build == {"context": ".", "dockerfile": "infra/Dockerfile"}


def test_runtime_lock_contains_no_development_dependencies() -> None:
    project = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    assert project["project"]["requires-python"] == ">=3.13,<3.14"
    assert project["build-system"] == {
        "requires": ["setuptools==80.9.0"],
        "build-backend": "setuptools.build_meta",
    }

    locked_requirements = tuple(
        Requirement(line)
        for line in RUNTIME_LOCK_PATH.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    locked = {
        canonicalize_name(requirement.name): requirement for requirement in locked_requirements
    }
    assert len(locked) == len(locked_requirements)
    assert all(requirement.marker is None for requirement in locked_requirements)
    assert all(str(requirement.specifier).startswith("==") for requirement in locked_requirements)

    direct = tuple(Requirement(value) for value in project["project"]["dependencies"])
    for requirement in direct:
        locked_requirement = locked[canonicalize_name(requirement.name)]
        assert locked_requirement.specifier == requirement.specifier

    assert set(locked) == {
        "alembic",
        "annotated-doc",
        "annotated-types",
        "anyio",
        "argon2-cffi",
        "argon2-cffi-bindings",
        "boto3",
        "botocore",
        "cffi",
        "click",
        "dnspython",
        "email-validator",
        "fastapi",
        "greenlet",
        "h11",
        "idna",
        "openai",
        "httpx2",
        "httpcore2",
        "jiter",
        "sniffio",
        "truststore",
        "jmespath",
        "mako",
        "markupsafe",
        "psycopg",
        "psycopg-binary",
        "pycparser",
        "pydantic",
        "pydantic-core",
        "pypdf",
        "python-dateutil",
        "pyyaml",
        "sqlalchemy",
        "s3transfer",
        "six",
        "starlette",
        "typing-extensions",
        "typing-inspection",
        "urllib3",
        "uvicorn",
    }
