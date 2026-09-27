"""Transport-facing runtime state owned by each FastAPI application."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

DATABASE_RUNTIME_STATE_KEY = "afos_database_runtime"
AUTHENTICATION_RUNTIME_STATE_KEY = "afos_authentication_runtime"
TENANCY_RUNTIME_STATE_KEY = "afos_tenancy_runtime"
CONVERSATION_RUNTIME_STATE_KEY = "afos_conversation_runtime"
PROJECT_RUNTIME_STATE_KEY = "afos_project_runtime"
INTAKE_RUNTIME_STATE_KEY = "afos_intake_runtime"
GOVERNED_EVALUATION_RUNTIME_STATE_KEY = "afos_governed_evaluation_runtime"


class ApplicationDatabaseRuntime(Protocol):
    """Transport-facing surface of the per-application database runtime."""

    def initialize(self, environ: Mapping[str, str] | None = None) -> None: ...

    def is_ready(self) -> bool: ...

    def dispose(self) -> None: ...


@dataclass(frozen=True, slots=True)
class ApplicationAuthenticationRuntime:
    service: object | None
    cookie_secure: bool
    authorized_emails: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ApplicationTenancyRuntime:
    authentication_service: object | None
    service: object | None


@dataclass(frozen=True, slots=True)
class ApplicationConversationRuntime:
    authentication_service: object | None
    service: object | None
    orchestrator: object | None = None
    evaluation_service: object | None = None


@dataclass(frozen=True, slots=True)
class ApplicationProjectRuntime:
    authentication_service: object | None
    service: object | None


@dataclass(frozen=True, slots=True)
class ApplicationIntakeRuntime:
    authentication_service: object | None
    service: object | None


@dataclass(frozen=True, slots=True)
class ApplicationGovernedEvaluationRuntime:
    authentication_service: object | None
    service: object | None


__all__ = [
    "AUTHENTICATION_RUNTIME_STATE_KEY",
    "DATABASE_RUNTIME_STATE_KEY",
    "INTAKE_RUNTIME_STATE_KEY",
    "GOVERNED_EVALUATION_RUNTIME_STATE_KEY",
    "PROJECT_RUNTIME_STATE_KEY",
    "TENANCY_RUNTIME_STATE_KEY",
    "ApplicationAuthenticationRuntime",
    "ApplicationDatabaseRuntime",
    "ApplicationIntakeRuntime",
    "ApplicationGovernedEvaluationRuntime",
    "ApplicationProjectRuntime",
    "ApplicationTenancyRuntime",
]
