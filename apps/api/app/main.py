"""Sole composition root for the AFOS backend application."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.adapters.release_registry_json_file import (
    RegistryAdapterError,
    RegistryAdapterErrorCode,
    load_governed_release_registry_json_file,
    load_release_registry_json_file,
)
from app.api.lib.deployment_config import (
    OriginValidationMiddleware,
    SecurityHeadersMiddleware,
    deployment_settings_from_env,
)
from app.api.lib.openapi import build_openapi_schema
from app.api.lib.runtime_state import (
    AUTHENTICATION_RUNTIME_STATE_KEY,
    CONVERSATION_RUNTIME_STATE_KEY,
    DATABASE_RUNTIME_STATE_KEY,
    GOVERNED_EVALUATION_RUNTIME_STATE_KEY,
    INTAKE_RUNTIME_STATE_KEY,
    PROJECT_RUNTIME_STATE_KEY,
    TENANCY_RUNTIME_STATE_KEY,
    ApplicationAuthenticationRuntime,
    ApplicationConversationRuntime,
    ApplicationDatabaseRuntime,
    ApplicationGovernedEvaluationRuntime,
    ApplicationIntakeRuntime,
    ApplicationProjectRuntime,
    ApplicationTenancyRuntime,
)
from app.api.routers.system import create_system_router
from app.api.v1.dependencies import StaticRegistryProvider
from app.api.v1.routers.auth import create_authentication_router
from app.api.v1.routers.conversations import create_conversation_router
from app.api.v1.routers.governed_evaluation import create_governed_evaluation_router
from app.api.v1.routers.intake import create_intake_router
from app.api.v1.routers.pre_eligibility import create_pre_eligibility_router
from app.api.v1.routers.projects import create_project_router
from app.api.v1.routers.tenancy import create_tenancy_router
from app.api.v2.dependencies import StaticGovernedRegistryProvider
from app.api.v2.routers.pre_eligibility import create_pre_eligibility_v2_router
from app.models.release_registry import RulePackReleaseRegistryV0
from app.rule_packs.release_registry_governance import RulePackReleaseRegistryV1

REGISTRY_PATH_ENVIRONMENT_VARIABLE = "AFOS_RULE_PACK_RELEASE_REGISTRY_PATH"
GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE = "AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH"
_ENVIRONMENT_VALUE_MISSING = object()


def create_app(
    registry: RulePackReleaseRegistryV0 | None = None,
    governed_registry: RulePackReleaseRegistryV1 | None = None,
    *,
    database_environ: Mapping[str, str] | None = None,
    authentication_environ: Mapping[str, str] | None = None,
    database_runtime_factory: Callable[[], ApplicationDatabaseRuntime] | None = None,
    project_service_factory: Callable[[object], object] | None = None,
    conversation_service_factory: Callable[[object], object] | None = None,
    conversation_evaluation_service_factory: Callable[[object, object], object] | None = None,
    intake_service_factory: Callable[[object], object] | None = None,
    governed_evaluation_service_factory: Callable[[object, object], object] | None = None,
    deployment_environ: Mapping[str, str] | None = None,
    llm_environ: Mapping[str, str] | None = None,
    smoke_budget=None,
) -> FastAPI:
    """Assemble the app, version-owned routers, dependencies, and metadata."""
    if database_runtime_factory is None:
        from app.db.runtime import DatabaseRuntime

        database_runtime_factory = DatabaseRuntime

    if project_service_factory is None:
        from app.db.projects import create_project_service

        project_service_factory = create_project_service

    if conversation_service_factory is None:
        from app.db.conversations import create_conversation_service

        conversation_service_factory = create_conversation_service
    if conversation_evaluation_service_factory is None:
        from app.db.conversations import create_conversation_evaluation_service

        conversation_evaluation_service_factory = create_conversation_evaluation_service

    if intake_service_factory is None:
        from app.db.intake import create_intake_service

        intake_service_factory = create_intake_service

    if governed_evaluation_service_factory is None:
        from app.db.governed_evaluation import create_governed_evaluation_service

        governed_evaluation_service_factory = create_governed_evaluation_service

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if getattr(application.state, DATABASE_RUNTIME_STATE_KEY, None) is not None:
            raise RuntimeError("AFOS database runtime is already active")
        runtime = database_runtime_factory()
        setattr(application.state, DATABASE_RUNTIME_STATE_KEY, runtime)
        authentication_runtime = None
        tenancy_runtime = None
        project_runtime = ApplicationProjectRuntime(
            authentication_service=None,
            service=None,
        )
        conversation_runtime = ApplicationConversationRuntime(None, None)
        intake_runtime = ApplicationIntakeRuntime(
            authentication_service=None,
            service=None,
        )
        governed_evaluation_runtime = ApplicationGovernedEvaluationRuntime(
            authentication_service=None,
            service=None,
        )
        try:
            try:
                runtime.initialize(database_environ)
                from app.api.lib.auth_config import authentication_settings_from_env

                try:
                    settings = authentication_settings_from_env(
                        database_environ
                        if authentication_environ is None
                        else authentication_environ
                    )
                except Exception:
                    authentication_runtime = ApplicationAuthenticationRuntime(
                        service=None,
                        cookie_secure=True,
                    )
                    tenancy_runtime = ApplicationTenancyRuntime(
                        authentication_service=None,
                        service=None,
                    )
                else:
                    service = None
                    session_factory = getattr(runtime, "session_factory", None)
                    if callable(session_factory):
                        try:
                            from app.db.auth import create_authentication_transaction_factory
                            from app.services.authentication import AuthenticationService

                            service = AuthenticationService(
                                create_authentication_transaction_factory(session_factory)
                            )
                        except Exception:
                            service = None
                    authentication_runtime = ApplicationAuthenticationRuntime(
                        service=service,
                        cookie_secure=settings.cookie_secure,
                        authorized_emails=settings.authorized_emails,
                    )
                    tenancy_service = None
                    if service is not None and callable(session_factory):
                        try:
                            from app.db.tenancy import create_tenancy_transaction_factory
                            from app.services.tenancy import TenancyService

                            tenancy_service = TenancyService(
                                create_tenancy_transaction_factory(session_factory)
                            )
                        except Exception:
                            tenancy_service = None
                    tenancy_runtime = ApplicationTenancyRuntime(
                        authentication_service=service,
                        service=tenancy_service,
                    )
                    project_service = None
                    if (
                        service is not None
                        and callable(session_factory)
                        and project_service_factory is not None
                    ):
                        try:
                            project_service = project_service_factory(session_factory)
                        except Exception:
                            project_service = None
                    project_runtime = ApplicationProjectRuntime(
                        authentication_service=service,
                        service=project_service,
                    )
                    conversation_service = None
                    if service is not None and callable(session_factory):
                        try:
                            conversation_service = conversation_service_factory(session_factory)
                        except Exception:
                            conversation_service = None
                    orchestrator = None
                    if conversation_service is not None:
                        from app.api.lib.llm_config import (
                            llm_provider_from_env,
                            llm_settings_from_env,
                        )
                        from app.api.lib.research_config import research_from_env
                        from app.services.conversation_orchestrator import ConversationOrchestrator

                        llm_environment = os.environ if llm_environ is None else llm_environ
                        llm_settings = llm_settings_from_env(llm_environment)
                        from app.adapters.openrouter import smoke_budget_from_env

                        openrouter_budget = smoke_budget if smoke_budget is not None else (
                            smoke_budget_from_env(llm_environment)
                            if "openrouter" in {
                                llm_environment.get("AFOS_LLM_PROVIDER", "").strip(),
                                llm_environment.get("AFOS_RESEARCH_PROVIDER", "").strip(),
                            } else None
                        )
                        provider = llm_provider_from_env(
                            llm_environment, llm_settings, openrouter_budget=openrouter_budget,
                        )
                        research_runner, research_settings = research_from_env(
                            llm_environment, openrouter_budget=openrouter_budget,
                        )
                        orchestrator = ConversationOrchestrator(
                            conversation_service, provider, llm_settings,
                            research_runner, research_settings,
                            budget=openrouter_budget,
                        )
                    conversation_evaluation_service = None
                    if conversation_service is not None:
                        try:
                            conversation_evaluation_service = conversation_evaluation_service_factory(
                                session_factory, governed_provider,
                            )
                        except Exception:
                            conversation_evaluation_service = None
                    conversation_runtime = ApplicationConversationRuntime(
                        service, conversation_service, orchestrator, conversation_evaluation_service,
                    )
                    intake_service = None
                    if service is not None and callable(session_factory):
                        try:
                            intake_service = intake_service_factory(session_factory)
                        except Exception:
                            intake_service = None
                    intake_runtime = ApplicationIntakeRuntime(
                        authentication_service=service,
                        service=intake_service,
                    )
                    governed_evaluation_service = None
                    if (
                        service is not None
                        and callable(session_factory)
                        and governed_provider is not None
                    ):
                        try:
                            governed_evaluation_service = governed_evaluation_service_factory(
                                session_factory, governed_provider
                            )
                        except Exception:
                            governed_evaluation_service = None
                    governed_evaluation_runtime = ApplicationGovernedEvaluationRuntime(
                        authentication_service=service,
                        service=governed_evaluation_service,
                    )
                setattr(
                    application.state,
                    AUTHENTICATION_RUNTIME_STATE_KEY,
                    authentication_runtime,
                )
                setattr(application.state, TENANCY_RUNTIME_STATE_KEY, tenancy_runtime)
                setattr(application.state, PROJECT_RUNTIME_STATE_KEY, project_runtime)
                setattr(application.state, CONVERSATION_RUNTIME_STATE_KEY, conversation_runtime)
                setattr(application.state, INTAKE_RUNTIME_STATE_KEY, intake_runtime)
                setattr(
                    application.state,
                    GOVERNED_EVALUATION_RUNTIME_STATE_KEY,
                    governed_evaluation_runtime,
                )
                yield
            except BaseException as error:
                try:
                    runtime.dispose()
                except BaseException:
                    BaseException.add_note(error, "AFOS database runtime shutdown also failed")
                raise
            else:
                runtime.dispose()
        finally:
            if getattr(application.state, DATABASE_RUNTIME_STATE_KEY, None) is runtime:
                delattr(application.state, DATABASE_RUNTIME_STATE_KEY)
            if hasattr(application.state, AUTHENTICATION_RUNTIME_STATE_KEY):
                delattr(application.state, AUTHENTICATION_RUNTIME_STATE_KEY)
            if hasattr(application.state, TENANCY_RUNTIME_STATE_KEY):
                delattr(application.state, TENANCY_RUNTIME_STATE_KEY)
            if hasattr(application.state, CONVERSATION_RUNTIME_STATE_KEY):
                delattr(application.state, CONVERSATION_RUNTIME_STATE_KEY)
            if hasattr(application.state, PROJECT_RUNTIME_STATE_KEY):
                delattr(application.state, PROJECT_RUNTIME_STATE_KEY)
            if hasattr(application.state, INTAKE_RUNTIME_STATE_KEY):
                delattr(application.state, INTAKE_RUNTIME_STATE_KEY)
            if hasattr(application.state, GOVERNED_EVALUATION_RUNTIME_STATE_KEY):
                delattr(application.state, GOVERNED_EVALUATION_RUNTIME_STATE_KEY)

    legacy_provider = None if registry is None else StaticRegistryProvider(registry)
    governed_provider = (
        None if governed_registry is None else StaticGovernedRegistryProvider(governed_registry)
    )
    settings = deployment_settings_from_env(deployment_environ)
    application = FastAPI(
        title="AFOS Domain API",
        description="Deterministic services for Agentic Finance OS.",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.api_docs_enabled else None,
        redoc_url="/redoc" if settings.api_docs_enabled else None,
        openapi_url="/openapi.json" if settings.api_docs_enabled else None,
    )
    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=list(settings.trusted_hosts),
    )
    application.add_middleware(
        OriginValidationMiddleware,
        allowed_origins=settings.allowed_origins,
    )
    application.add_middleware(
        SecurityHeadersMiddleware,
        strict_transport_security=settings.environment in {"alpha", "production"},
    )
    application.include_router(create_pre_eligibility_router(legacy_provider))
    application.include_router(create_pre_eligibility_v2_router(governed_provider))

    def authentication_runtime_provider(request: Request):
        return getattr(request.app.state, AUTHENTICATION_RUNTIME_STATE_KEY, None)

    application.include_router(create_authentication_router(authentication_runtime_provider))

    def tenancy_runtime_provider(request: Request):
        return getattr(request.app.state, TENANCY_RUNTIME_STATE_KEY, None)

    application.include_router(create_tenancy_router(tenancy_runtime_provider))

    def project_runtime_provider(request: Request):
        return getattr(request.app.state, PROJECT_RUNTIME_STATE_KEY, None)

    application.include_router(create_project_router(project_runtime_provider))

    def conversation_runtime_provider(request: Request):
        return getattr(request.app.state, CONVERSATION_RUNTIME_STATE_KEY, None)

    application.include_router(create_conversation_router(conversation_runtime_provider))

    def intake_runtime_provider(request: Request):
        return getattr(request.app.state, INTAKE_RUNTIME_STATE_KEY, None)

    application.include_router(create_intake_router(intake_runtime_provider))

    def governed_evaluation_runtime_provider(request: Request):
        return getattr(request.app.state, GOVERNED_EVALUATION_RUNTIME_STATE_KEY, None)

    application.include_router(
        create_governed_evaluation_router(governed_evaluation_runtime_provider)
    )
    application.include_router(create_system_router())

    def application_openapi() -> dict[str, object]:
        return build_openapi_schema(application)

    application.openapi = application_openapi
    return application


def _configured_registry_path(source: Mapping[str, str], variable: str) -> Path | None:
    try:
        configured_path = source.get(variable, _ENVIRONMENT_VALUE_MISSING)
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID) from None
    if configured_path is _ENVIRONMENT_VALUE_MISSING:
        return None
    try:
        if type(configured_path) is not str:
            raise TypeError
        if not configured_path.strip() or "\x00" in configured_path:
            raise ValueError
        return Path(configured_path)
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.PATH_INVALID) from None


def create_configured_app(
    environ: Mapping[str, str] | None = None, *, smoke_budget=None,
) -> FastAPI:
    source = os.environ if environ is None else environ
    registry_path = _configured_registry_path(source, REGISTRY_PATH_ENVIRONMENT_VARIABLE)
    governed_registry_path = _configured_registry_path(
        source, GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE
    )
    profile = source.get("AFOS_RUNTIME_PROFILE", "governed")
    if profile not in {"governed", "research"}:
        raise RegistryAdapterError(RegistryAdapterErrorCode.CONFIGURATION_MISSING)
    if registry_path is None and governed_registry_path is None and profile != "research":
        raise RegistryAdapterError(RegistryAdapterErrorCode.CONFIGURATION_MISSING)
    try:
        registry = None if registry_path is None else load_release_registry_json_file(registry_path)
    except RegistryAdapterError as error:
        if type(error) is RegistryAdapterError and type(error.code) is RegistryAdapterErrorCode:
            raise RegistryAdapterError(error.code) from None
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None
    try:
        governed_registry = (
            None
            if governed_registry_path is None
            else load_governed_release_registry_json_file(governed_registry_path)
        )
    except RegistryAdapterError as error:
        if type(error) is RegistryAdapterError and type(error.code) is RegistryAdapterErrorCode:
            raise RegistryAdapterError(error.code) from None
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None
    except Exception:
        raise RegistryAdapterError(RegistryAdapterErrorCode.REGISTRY_INCOHERENT) from None
    return create_app(
        registry=registry,
        governed_registry=governed_registry,
        database_environ=environ,
        deployment_environ=environ,
        llm_environ=environ,
        smoke_budget=smoke_budget,
    )


app = create_app()
