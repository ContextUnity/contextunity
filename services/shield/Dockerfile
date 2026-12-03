# syntax=docker/dockerfile:1
FROM python:3.13.9-slim-bookworm
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.13.11 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
COPY packages/core packages/core
COPY services/shield services/shield
COPY infrastructure/docker/shield/entrypoint.sh /entrypoint.sh
COPY --chmod=0755 infrastructure/docker/data-dir-guard.sh /usr/local/bin/data-dir-guard

# /data/shield is owned by the runtime user so a fresh shield_data volume
# inherits it and the entrypoint can persist the generated master key.
RUN uv sync --frozen --no-dev --package contextunity-shield \
    && chmod +x /entrypoint.sh \
    && useradd --system --uid 10001 --user-group --no-create-home \
       --home-dir /nonexistent --shell /usr/sbin/nologin contextunity \
    && install -d -o contextunity -g contextunity -m 0700 /data/shield

ENV UV_NO_SYNC=1
ENV PATH="/app/.venv/bin:$PATH"
USER contextunity
WORKDIR /app/services/shield
ENTRYPOINT ["/usr/local/bin/data-dir-guard", "/data/shield", "/entrypoint.sh"]
CMD ["contextshield", "serve"]
