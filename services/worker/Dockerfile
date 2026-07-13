# syntax=docker/dockerfile:1
FROM python:3.13-slim
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
COPY packages/core packages/core
COPY services/worker services/worker

RUN uv sync --frozen --no-dev --package contextunity-worker

ENV UV_NO_SYNC=1
ENV PATH="/app/.venv/bin:$PATH"
WORKDIR /app/services/worker
CMD ["contextworker", "serve"]
