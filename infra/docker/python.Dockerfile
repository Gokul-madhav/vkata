# syntax=docker/dockerfile:1.7
# One Dockerfile for every Python service. Build with:
#   --build-arg PACKAGE=vkata-api|vkata-worker|vkata-voice-engine --build-arg APP_DIR=api|worker|voice-engine
# Targets: runtime (default, non-root, no dev tools) and dev (whole workspace + dev tools, for
# `make test/lint/typecheck`; the repo is bind-mounted over /src).

ARG PYTHON_IMAGE=python:3.12.12-slim-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.11.32

FROM ${UV_IMAGE} AS uv

# ---------- builder: resolve and install one package from the locked workspace ----------
FROM ${PYTHON_IMAGE} AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
ARG PACKAGE
# Dependency layer first (cached until a pyproject or the lockfile changes).
COPY pyproject.toml uv.lock ./
COPY packages/shared-schemas/pyproject.toml packages/shared-schemas/
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
COPY apps/voice-engine/pyproject.toml apps/voice-engine/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package ${PACKAGE}
COPY packages packages
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY apps/voice-engine apps/voice-engine
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package ${PACKAGE}

# ---------- runtime ----------
FROM ${PYTHON_IMAGE} AS runtime
# libsndfile: audio I/O used by Pipecat (harmless for api/worker, keeps one base image).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libsndfile1 ca-certificates curl \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home --shell /usr/sbin/nologin app
COPY --from=builder /opt/venv /opt/venv
ARG APP_DIR
# Non-package runtime files (alembic.ini + migrations for the api); code runs from the venv.
COPY --chown=app apps/${APP_DIR} /app
WORKDIR /app
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER app
EXPOSE 8000

# ---------- dev / tools ----------
FROM ${PYTHON_IMAGE} AS dev
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update \
 && apt-get install -y --no-install-recommends libsndfile1 ca-certificates make git \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home app
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1
WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY packages/shared-schemas/pyproject.toml packages/shared-schemas/
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
COPY apps/voice-engine/pyproject.toml apps/voice-engine/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --all-packages --no-install-workspace
COPY packages packages
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY apps/voice-engine apps/voice-engine
# Editable installs point at /src, which `docker compose run tools` bind-mounts with live code.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --all-packages \
 && chown -R app /opt/venv /src
USER app
