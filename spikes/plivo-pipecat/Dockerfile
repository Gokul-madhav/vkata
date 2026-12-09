# Phase 0.5 spike image. Linux avoids Windows Application Control blocking native wheels.
FROM python:3.11.11-slim-bookworm

RUN apt-get update \
 && apt-get install -y --no-install-recommends libsndfile1 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY spike ./spike
COPY scripts ./scripts

RUN useradd --create-home --uid 10001 spike && mkdir -p /app/results && chown spike /app/results
USER spike

EXPOSE 7860
CMD ["uvicorn", "spike.server:app", "--host", "0.0.0.0", "--port", "7860"]
