# syntax=docker/dockerfile:1
FROM python:3.13.9-slim-bookworm
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.13.11 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
COPY packages/core packages/core
COPY services/forge services/forge
COPY --chmod=0755 infrastructure/docker/data-dir-guard.sh /usr/local/bin/data-dir-guard

RUN uv sync --frozen --no-dev --package contextunity-forge \
    && useradd --system --uid 10001 --user-group --no-create-home \
       --home-dir /nonexistent --shell /usr/sbin/nologin contextunity \
    && install -d -o contextunity -g contextunity -m 0750 /data/forge

ENV UV_NO_SYNC=1
ENV PATH="/app/.venv/bin:$PATH"
# FORGE_HTTP_TLS_MODE is deliberately unset: the deployer chooses native or
# proxy TLS; plaintext is opt-in only in the local-dev compose profile.
ENV FORGE_HTTP_HOST=0.0.0.0
USER contextunity
WORKDIR /app/services/forge
ENTRYPOINT ["/usr/local/bin/data-dir-guard", "/data/forge"]
CMD ["python", "-m", "contextunity.forge"]
