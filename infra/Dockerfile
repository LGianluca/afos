FROM python:3.13.7-slim-bookworm AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

COPY apps/api/pyproject.toml ./pyproject.toml
COPY apps/api/requirements-runtime.lock ./requirements-runtime.lock
COPY apps/api/app ./app

RUN python -m pip wheel \
    --constraint requirements-runtime.lock \
    --wheel-dir /wheels \
    .


FROM python:3.13.7-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin

RUN groupadd --system --gid 10001 afos \
    && useradd \
        --system \
        --uid 10001 \
        --gid afos \
        --home-dir /nonexistent \
        --no-create-home \
        afos

WORKDIR /srv/afos

COPY --from=builder /wheels /wheels

RUN python -m pip install \
        --no-cache-dir \
        --no-index \
        --find-links=/wheels \
        afos-api==0.1.0 \
    && rm -rf /wheels

COPY --chown=afos:afos apps/api/alembic.ini ./alembic.ini
COPY --chown=afos:afos apps/api/alembic ./alembic
COPY --chown=afos:afos rule-packs ./rule-packs

RUN mkdir -p /var/lib/afos-rule-pack-registry \
    && chown afos:afos /var/lib/afos-rule-pack-registry

COPY --chown=root:root infra/afos-secret-entrypoint.sh /usr/local/bin/afos-secret-entrypoint

RUN chmod 0555 /usr/local/bin/afos-secret-entrypoint

USER 10001:10001

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:create_configured_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
