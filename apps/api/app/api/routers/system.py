"""Health and readiness routes for the AFOS API."""

from fastapi import APIRouter, Request
from starlette.responses import JSONResponse

from app.api.lib.runtime_state import (
    AUTHENTICATION_RUNTIME_STATE_KEY,
    CONVERSATION_RUNTIME_STATE_KEY,
    DATABASE_RUNTIME_STATE_KEY,
    INTAKE_RUNTIME_STATE_KEY,
    PROJECT_RUNTIME_STATE_KEY,
    TENANCY_RUNTIME_STATE_KEY,
)
from app.api.schemas.system import HealthResponse

READINESS_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


def create_system_router() -> APIRouter:
    router = APIRouter()

    def _health_response() -> HealthResponse:
        return HealthResponse(status="ok", service="afos-api", version="0.1.0")

    @router.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return _health_response()

    @router.get("/health/live", response_model=HealthResponse, include_in_schema=False)
    def liveness() -> HealthResponse:
        return _health_response()

    @router.get("/health/diagnostic", response_model=HealthResponse, include_in_schema=False)
    def diagnostic() -> HealthResponse:
        # Keep diagnostics deliberately non-sensitive; infrastructure owns detail.
        return _health_response()

    @router.get("/ready", include_in_schema=False)
    def readiness(request: Request) -> JSONResponse:
        runtime = getattr(request.app.state, DATABASE_RUNTIME_STATE_KEY, None)
        try:
            auth_runtime = getattr(request.app.state, AUTHENTICATION_RUNTIME_STATE_KEY, None)
            tenancy_runtime = getattr(request.app.state, TENANCY_RUNTIME_STATE_KEY, None)
            project_runtime = getattr(request.app.state, PROJECT_RUNTIME_STATE_KEY, None)
            conversation_runtime = getattr(request.app.state, CONVERSATION_RUNTIME_STATE_KEY, None)
            intake_runtime = getattr(request.app.state, INTAKE_RUNTIME_STATE_KEY, None)
            ready = (
                runtime is not None
                and runtime.is_ready() is True
                and auth_runtime is not None
                and auth_runtime.service is not None
                and tenancy_runtime is not None
                and tenancy_runtime.service is not None
                and project_runtime is not None
                and project_runtime.authentication_service is not None
                and project_runtime.service is not None
                and conversation_runtime is not None
                and conversation_runtime.authentication_service is not None
                and conversation_runtime.service is not None
                and intake_runtime is not None
                and intake_runtime.authentication_service is not None
                and intake_runtime.service is not None
            )
        except Exception:
            ready = False
        return JSONResponse(
            {"status": "ready" if ready else "not_ready"},
            status_code=200 if ready else 503,
            headers=READINESS_HEADERS,
        )

    return router


__all__ = ["READINESS_HEADERS", "create_system_router"]
