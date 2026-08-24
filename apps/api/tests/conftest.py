"""Suite-wide warning preflight installed before TestClient imports."""

import warnings

from starlette import exceptions as starlette_exceptions

StarletteDeprecationWarning = getattr(
    starlette_exceptions,
    "StarletteDeprecationWarning",
    DeprecationWarning,
)
STARLETTE_TESTCLIENT_WARNING = (
    r"^Setting per-request cookies=<\.\.\.> is being deprecated, because the expected "
    r"behaviour on cookie persistence is ambiguous\. Set cookies directly on the client "
    r"instance instead\.$"
)
STARLETTE_HTTPX_WARNING = (
    r"^Using `httpx` with `starlette\.testclient` is deprecated; "
    r"install `httpx2` instead\.$"
)
STARLETTE_TESTCLIENT_MODULE = r"^starlette\.testclient$"
STARLETTE_HTTPX_MODULE = r"^fastapi\.testclient$"


def _install_starlette_testclient_warning_filter() -> None:
    warnings.filterwarnings(
        "ignore",
        message=STARLETTE_HTTPX_WARNING,
        category=StarletteDeprecationWarning,
        module=STARLETTE_HTTPX_MODULE,
        append=False,
    )
    warnings.filterwarnings(
        "ignore",
        message=STARLETTE_TESTCLIENT_WARNING,
        category=StarletteDeprecationWarning,
        module=STARLETTE_TESTCLIENT_MODULE,
        append=False,
    )


_install_starlette_testclient_warning_filter()


def pytest_sessionstart(session) -> None:
    """Reassert the exact filter after pytest configures warning capture, before collection."""
    del session
    _install_starlette_testclient_warning_filter()
