# syntax=docker/dockerfile:1
FROM python:3.13-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY packages/core packages/core
COPY services/forge services/forge

WORKDIR /app/services/forge

# Dev monorepo uses workspace=true for core; Docker resolves deps like a published package (PyPI).
RUN sed -i 's|contextunity-core = { workspace = true }|contextunity-core = { path = "../../packages/core", editable = true }|' pyproject.toml \
    && uv sync --no-dev

ENV FORGE_HTTP_HOST=0.0.0.0
CMD ["uv", "run", "python", "-m", "contextunity.forge"]
