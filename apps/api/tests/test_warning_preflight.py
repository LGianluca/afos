"""Negative controls for the exact Starlette TestClient warning filter."""

import warnings

import pytest
from conftest import (
    STARLETTE_TESTCLIENT_MODULE,
    STARLETTE_TESTCLIENT_WARNING,
    StarletteDeprecationWarning,
)

MESSAGE = "Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead."


def _install_exact_filter() -> None:
    warnings.simplefilter("error")
    warnings.filterwarnings(
        "ignore",
        message=STARLETTE_TESTCLIENT_WARNING,
        category=StarletteDeprecationWarning,
        module=STARLETTE_TESTCLIENT_MODULE,
        append=False,
    )


def _emit(message: str, category: type[Warning], module: str) -> None:
    warnings.warn_explicit(
        message,
        category,
        filename="warning_preflight.py",
        lineno=1,
        module=module,
    )


def test_exact_starlette_testclient_warning_is_suppressed() -> None:
    with warnings.catch_warnings():
        _install_exact_filter()
        _emit(MESSAGE, StarletteDeprecationWarning, "fastapi.testclient")


@pytest.mark.parametrize(
    ("message", "category", "module"),
    [
        (MESSAGE + " changed", StarletteDeprecationWarning, "fastapi.testclient"),
        (MESSAGE, UserWarning, "fastapi.testclient"),
        (MESSAGE, StarletteDeprecationWarning, "starlette.testclient"),
        ("normal user warning", UserWarning, "ordinary.module"),
    ],
)
def test_nonmatching_warnings_are_not_suppressed(
    message: str, category: type[Warning], module: str
) -> None:
    with warnings.catch_warnings(), pytest.raises(category):
        _install_exact_filter()
        _emit(message, category, module)
