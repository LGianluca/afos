"""Version 1 server-side session authentication router."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.api.lib.auth_config import DEFAULT_SESSION_COOKIE_SECURE
from app.api.lib.errors import SECURITY_HEADERS
from app.api.lib.request import parse_restricted_json_object
from app.api.v1.errors.auth import AuthApiError, auth_error_response
from app.api.v1.schemas.auth import (
    LoginRequest,
    LoginResponse,
    RegistrationRequest,
    UserRead,
)
from app.core.identity import EmailIdentityError, normalize_email
from app.services.authentication import AuthenticatedUser, AuthenticationService

SESSION_COOKIE_NAME = "afos_session"
SESSION_MAX_AGE_SECONDS = 30 * 24 * 60 * 60


class AuthenticationHttpRuntime(Protocol):
    service: AuthenticationService | None
    cookie_secure: bool


AuthenticationRuntimeProvider = Callable[[Request], AuthenticationHttpRuntime | None]


def _cookie_secure(runtime: AuthenticationHttpRuntime | None) -> bool:
    return DEFAULT_SESSION_COOKIE_SECURE if runtime is None else runtime.cookie_secure


def _user_read(user: AuthenticatedUser) -> UserRead:
    return UserRead(
        user_id=user.user_id,
        email=user.email,
        display_name=user.display_name,
        status=user.status,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def _is_authorized(runtime: AuthenticationHttpRuntime, email: object) -> bool:
    allowlist = getattr(runtime, "authorized_emails", frozenset())
    if not allowlist:
        return True
    try:
        return normalize_email(email) in allowlist
    except EmailIdentityError:
        return False


async def _payload(request: Request, model: type[RegistrationRequest] | type[LoginRequest]):
    text = await parse_restricted_json_object(request)
    try:
        return model.model_validate_json(text, strict=True)
    except Exception:
        from app.services.authentication import AuthenticationValidationError

        raise AuthenticationValidationError("authentication request is invalid") from None


def _cookie_headers() -> dict[str, object]:
    return {
        "Set-Cookie": {
            "description": (
                "HttpOnly afos_session cookie; SameSite=Lax; Path=/; absolute Max-Age "
                "of 30 days; Secure follows server configuration"
            ),
            "schema": {"type": "string"},
        }
    }


def _security_headers() -> dict[str, object]:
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


def _response_headers(*, cookie: bool = False) -> dict[str, object]:
    headers = _security_headers()
    if cookie:
        headers.update(_cookie_headers())
    return headers


def _error_contract(description: str) -> dict[str, object]:
    return {
        "model": AuthApiError,
        "description": description,
        "headers": _security_headers(),
    }


def _request_body(schema_name: str) -> dict[str, object]:
    return {
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": {"$ref": f"#/components/schemas/{schema_name}"}}
            },
        }
    }


def _delete_session_cookie(response: Response, *, secure: bool) -> Response:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )
    return response


def create_authentication_router(
    runtime_provider: AuthenticationRuntimeProvider,
) -> APIRouter:
    router = APIRouter(prefix="/v1/auth", tags=["authentication"])

    @router.post(
        "/register",
        operation_id="registerAuthenticationV1",
        status_code=201,
        response_model=UserRead,
        responses={
            201: {"description": "Registered user", "headers": _response_headers()},
            400: _error_contract("Invalid request"),
            409: _error_contract("Registration conflict"),
            500: _error_contract("Internal authentication failure"),
            503: _error_contract("Authentication unavailable"),
        },
        openapi_extra=_request_body("RegistrationRequest"),
    )
    async def register(request: Request, response: Response) -> UserRead | JSONResponse:
        runtime = runtime_provider(request)
        if runtime is None or runtime.service is None:
            from app.persistence.errors import PersistenceUnavailableError

            return auth_error_response(PersistenceUnavailableError())
        try:
            payload = await _payload(request, RegistrationRequest)
            if not _is_authorized(runtime, payload.email):
                from app.services.authentication import AuthenticationFailedError

                raise AuthenticationFailedError("authentication failed")
            user = runtime.service.register(payload.email, payload.display_name, payload.password)
        except Exception as error:
            return auth_error_response(error)
        response.headers.update(SECURITY_HEADERS)
        return _user_read(user)

    @router.post(
        "/login",
        operation_id="loginAuthenticationV1",
        response_model=LoginResponse,
        responses={
            200: {"description": "Authenticated user", "headers": _response_headers(cookie=True)},
            400: _error_contract("Invalid request"),
            401: _error_contract("Authentication failed"),
            500: _error_contract("Internal authentication failure"),
            503: _error_contract("Authentication unavailable"),
        },
        openapi_extra=_request_body("LoginRequest"),
    )
    async def login(request: Request, response: Response) -> LoginResponse | JSONResponse:
        runtime = runtime_provider(request)
        if runtime is None or runtime.service is None:
            from app.persistence.errors import PersistenceUnavailableError

            return auth_error_response(PersistenceUnavailableError())
        try:
            payload = await _payload(request, LoginRequest)
            if not _is_authorized(runtime, payload.email):
                from app.services.authentication import AuthenticationFailedError

                raise AuthenticationFailedError("authentication failed")
            result = runtime.service.authenticate(payload.email, payload.password)
        except Exception as error:
            return auth_error_response(error)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=result.session_token,
            max_age=SESSION_MAX_AGE_SECONDS,
            httponly=True,
            secure=runtime.cookie_secure,
            samesite="lax",
            path="/",
        )
        response.headers.update(SECURITY_HEADERS)
        return LoginResponse(user=_user_read(result.user))

    @router.post(
        "/logout",
        operation_id="logoutAuthenticationV1",
        status_code=204,
        response_class=Response,
        responses={
            204: {
                "description": "Session revoked and cookie removed",
                "headers": _response_headers(cookie=True),
            },
            500: _error_contract("Internal authentication failure"),
            503: _error_contract("Authentication unavailable"),
        },
    )
    def logout(request: Request) -> Response:
        runtime = runtime_provider(request)
        if runtime is None or runtime.service is None:
            from app.persistence.errors import PersistenceUnavailableError

            return _delete_session_cookie(
                auth_error_response(PersistenceUnavailableError()),
                secure=_cookie_secure(runtime),
            )
        token = request.cookies.get(SESSION_COOKIE_NAME)
        try:
            runtime.service.logout(token)
        except Exception as error:
            return _delete_session_cookie(auth_error_response(error), secure=runtime.cookie_secure)
        response = Response(status_code=204, headers=SECURITY_HEADERS)
        return _delete_session_cookie(response, secure=runtime.cookie_secure)

    @router.get(
        "/me",
        operation_id="readCurrentAuthenticationV1",
        response_model=UserRead,
        responses={
            200: {"description": "Authenticated user", "headers": _response_headers()},
            401: _error_contract("Authentication required"),
            500: _error_contract("Internal authentication failure"),
            503: _error_contract("Authentication unavailable"),
        },
    )
    def me(request: Request, response: Response) -> UserRead | JSONResponse:
        runtime = runtime_provider(request)
        if runtime is None or runtime.service is None:
            from app.persistence.errors import PersistenceUnavailableError

            return auth_error_response(PersistenceUnavailableError())
        try:
            user = runtime.service.resolve_current_session(request.cookies.get(SESSION_COOKIE_NAME))
        except Exception as error:
            return auth_error_response(error)
        response.headers.update(SECURITY_HEADERS)
        return _user_read(user)

    return router


__all__ = [
    "SESSION_COOKIE_NAME",
    "SESSION_MAX_AGE_SECONDS",
    "AuthenticationHttpRuntime",
    "create_authentication_router",
]
