# syntax=docker/dockerfile:1
FROM python:3.13-slim
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
COPY packages/core packages/core
COPY services/shield services/shield
COPY infrastructure/docker/shield/entrypoint.sh /entrypoint.sh

RUN uv sync --frozen --no-dev --package contextunity-shield \
    && chmod +x /entrypoint.sh

ENV UV_NO_SYNC=1
ENV PATH="/app/.venv/bin:$PATH"
WORKDIR /app/services/shield
ENTRYPOINT ["/entrypoint.sh"]
CMD ["contextshield", "serve"]
