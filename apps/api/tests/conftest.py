"""Suite-wide warning preflight installed before TestClient imports."""

import warnings

from starlette import exceptions as starlette_exceptions

StarletteDeprecationWarning = getattr(
    starlette_exceptions,
    "StarletteDeprecationWarning",
    DeprecationWarning,
)
STARLETTE_TESTCLIENT_WARNING = (
    r"^Using `httpx` with `starlette\.testclient` is deprecated; "
    r"install `httpx2` instead\.$"
)
STARLETTE_TESTCLIENT_MODULE = r"^fastapi\.testclient$"

warnings.filterwarnings(
    "ignore",
    message=STARLETTE_TESTCLIENT_WARNING,
    category=StarletteDeprecationWarning,
    module=STARLETTE_TESTCLIENT_MODULE,
    append=False,
)
