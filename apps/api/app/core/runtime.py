"""ASGI request-time database wiring."""

from __future__ import annotations

import os
from collections.abc import Generator, Mapping

from fastapi import HTTPException, Request, status
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import (
    DatabaseConfigurationError,
    create_engine_from_url,
    create_session_factory,
    database_url_from_env,
)

_SESSION_FACTORY_STATE_KEY = "afos_database_session_factory"
_ENGINE_STATE_KEY = "afos_database_engine"


def configure_database(application: object, environ: Mapping[str, str] | None = None) -> None:
    database_url = database_url_from_env(environ)
    engine = create_engine_from_url(database_url)
    state = application.state
    previous_engine: Engine | None = getattr(state, _ENGINE_STATE_KEY, None)
    setattr(state, _ENGINE_STATE_KEY, engine)
    setattr(state, _SESSION_FACTORY_STATE_KEY, create_session_factory(engine))
    if previous_engine is not None:
        previous_engine.dispose()


def get_db(request: Request) -> Generator[Session, None, None]:
    factory = getattr(request.app.state, _SESSION_FACTORY_STATE_KEY, None)
    if factory is None:
        try:
            configure_database(request.app, os.environ)
        except DatabaseConfigurationError as error:
            raise HTTPException(503, "Authentication database is unavailable") from error
        factory = getattr(request.app.state, _SESSION_FACTORY_STATE_KEY)
    session = factory()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
