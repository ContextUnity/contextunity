# syntax=docker/dockerfile:1
FROM python:3.13.9-slim-bookworm
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.13.11 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
COPY packages/core packages/core
COPY services/router services/router

RUN uv sync --frozen --no-dev --package contextunity-router \
    && useradd --system --uid 10001 --user-group --no-create-home \
       --home-dir /nonexistent --shell /usr/sbin/nologin contextunity

ENV UV_NO_SYNC=1
ENV PATH="/app/.venv/bin:$PATH"
USER contextunity
WORKDIR /app/services/router
CMD ["contextrouter", "serve"]
