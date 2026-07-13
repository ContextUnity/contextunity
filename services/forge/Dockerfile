# syntax=docker/dockerfile:1
FROM python:3.13-slim
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
COPY packages/core packages/core
COPY services/forge services/forge

RUN uv sync --frozen --no-dev --package contextunity-forge

ENV UV_NO_SYNC=1
ENV PATH="/app/.venv/bin:$PATH"
ENV FORGE_HTTP_HOST=0.0.0.0
WORKDIR /app/services/forge
CMD ["python", "-m", "contextunity.forge"]
