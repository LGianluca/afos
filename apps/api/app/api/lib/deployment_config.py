"""Fail-closed deployment policy and response security boundary."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_ENVIRON = "AFOS_ENV"
_ORIGINS = "AFOS_ALLOWED_ORIGINS"
_HOSTS = "AFOS_TRUSTED_HOSTS"
_DOCS = "AFOS_API_DOCS_ENABLED"
_MAX_UPLOAD = "AFOS_MAX_UPLOAD_BYTES"
_DEFAULT_LOCAL_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")
_DEFAULT_LOCAL_HOSTS = ("localhost", "127.0.0.1", "testserver")


class DeploymentConfigurationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class DeploymentSettings:
    environment: str
    allowed_origins: tuple[str, ...]
    trusted_hosts: tuple[str, ...]
    api_docs_enabled: bool
    max_upload_bytes: int


def _csv(source: Mapping[str, str], name: str, default: Sequence[str] = ()) -> tuple[str, ...]:
    raw = source.get(name)
    if raw is None:
        return tuple(default)
    if type(raw) is not str:
        raise DeploymentConfigurationError("deployment configuration is invalid")
    values = tuple(item.strip() for item in raw.split(","))
    if not values or any(not item or len(item) > 255 for item in values):
        raise DeploymentConfigurationError("deployment configuration is invalid")
    return values


def _origins(source: Mapping[str, str], environment: str) -> tuple[str, ...]:
    values = _csv(source, _ORIGINS, _DEFAULT_LOCAL_ORIGINS if environment == "local" else ())
    for value in values:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise DeploymentConfigurationError("deployment configuration is invalid")
    return tuple(value.rstrip("/") for value in values)


def deployment_settings_from_env(
    environ: Mapping[str, str] | None = None,
) -> DeploymentSettings:
    source = os.environ if environ is None else environ
    try:
        environment = source.get(_ENVIRON, "local")
        if environment not in {"local", "alpha", "production"}:
            raise DeploymentConfigurationError("deployment configuration is invalid")
        hosts = _csv(source, _HOSTS, _DEFAULT_LOCAL_HOSTS if environment == "local" else ())
        if any("/" in value or "://" in value or value == "*" for value in hosts):
            raise DeploymentConfigurationError("deployment configuration is invalid")
        origins = _origins(source, environment)
        if environment != "local" and (not hosts or not origins):
            raise DeploymentConfigurationError("deployment configuration is invalid")
        docs_value = source.get(_DOCS, "true" if environment == "local" else "false")
        if docs_value not in {"true", "false"}:
            raise DeploymentConfigurationError("deployment configuration is invalid")
        raw_limit = source.get(_MAX_UPLOAD, "1048576")
        limit = int(raw_limit)
        if not 1 <= limit <= 9_223_372_036_854_775_807:
            raise DeploymentConfigurationError("deployment configuration is invalid")
    except DeploymentConfigurationError:
        raise
    except Exception:
        raise DeploymentConfigurationError("deployment configuration is invalid") from None
    return DeploymentSettings(environment, origins, hosts, docs_value == "true", limit)


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, *, strict_transport_security: bool) -> None:
        self.app = app
        self.strict_transport_security = strict_transport_security

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def secure_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                names = {name.lower() for name, _ in headers}
                additions = (
                    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                )
                if self.strict_transport_security:
                    additions += (
                        (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
                    )
                headers.extend((name, value) for name, value in additions if name not in names)
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, secure_send)


class RequestSizeLimitMiddleware:
    """Reject oversized declared HTTP requests before application dispatch."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            raw_length = next(
                (value for key, value in scope["headers"] if key == b"content-length"),
                None,
            )
            if raw_length is not None:
                try:
                    too_large = int(raw_length) > self.max_bytes
                except (TypeError, ValueError):
                    too_large = True
                if too_large:
                    await self._reject(send)
                    return
        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(send: Send) -> None:
        body = b'{"status":"request_too_large"}'
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"cache-control", b"no-store"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class OriginValidationMiddleware:
    def __init__(self, app: ASGIApp, *, allowed_origins: tuple[str, ...]) -> None:
        self.app = app
        self.allowed_origins = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("method") in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = next(
                (value.decode("latin-1") for key, value in scope["headers"] if key == b"origin"),
                None,
            )
            if origin is not None and origin.rstrip("/") not in self.allowed_origins:
                await self._reject(send)
                return
        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(send: Send) -> None:
        body = b'{"status":"invalid_request"}'
        await send(
            {
                "type": "http.response.start",
                "status": 400,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"cache-control", b"no-store"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


__all__ = [
    "DeploymentConfigurationError",
    "DeploymentSettings",
    "OriginValidationMiddleware",
    "RequestSizeLimitMiddleware",
    "SecurityHeadersMiddleware",
    "deployment_settings_from_env",
]
