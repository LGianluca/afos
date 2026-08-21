from __future__ import annotations

from logging.config import fileConfig

import app.db.models.password_credential  # noqa: F401
import app.db.models.tenancy  # noqa: F401
import app.db.models.user  # noqa: F401
import app.db.models.user_session  # noqa: F401
from alembic import context
from app.db.base import Base
from app.db.session import create_engine_from_url, database_url_from_env

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=database_url_from_env(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine_from_url(database_url_from_env())
    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
