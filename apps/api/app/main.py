import os
from collections.abc import Mapping
from pathlib import Path

from fastapi import FastAPI

from app.adapters.release_registry_json_file import (
    RegistryAdapterError,
    RegistryAdapterErrorCode,
    load_governed_release_registry_json_file,
    load_release_registry_json_file,
)
from app.api.composition import create_app

REGISTRY_PATH_ENVIRONMENT_VARIABLE = "AFOS_RULE_PACK_RELEASE_REGISTRY_PATH"
GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE = "AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH"
_ENVIRONMENT_VALUE_MISSING = object()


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


def create_configured_app(environ: Mapping[str, str] | None = None) -> FastAPI:
    source = os.environ if environ is None else environ
    registry_path = _configured_registry_path(source, REGISTRY_PATH_ENVIRONMENT_VARIABLE)
    governed_registry_path = _configured_registry_path(
        source, GOVERNED_REGISTRY_PATH_ENVIRONMENT_VARIABLE
    )
    if registry_path is None and governed_registry_path is None:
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
    )


app = create_app()
