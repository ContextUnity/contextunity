---
title: "ContextForge"
doc_type: guide
---

# ContextForge

Operator observability dashboard and operational CLI.

> **Canonical architecture & invariants:** [ContextForge architecture](../../docs/architecture/forge-service.md).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`lifespan`](src/contextunity/forge/app.py) | Starlette ASGI lifecycle manager for the Forge web dashboard |
| [`healthz`](src/contextunity/forge/app.py) | `GET /healthz` liveness endpoint |
| [`BrainAdminClient`](src/contextunity/forge/data/brain_admin_client.py) | Authenticated Brain Admin gRPC client for bounded observability queries |

## Auth (local)

```bash
contextunity local auth login
contextunity local up    # sets bearer + local HMAC verifier env for Forge background clients
```

Open `/login/` and paste the operator bearer to start a browser session. The
process bearer never authenticates an unauthenticated HTTP request. API clients
send the bearer in one `Authorization: Bearer` or `X-Context-Token` header.

Standalone — see [docs/reference/operator-auth.md](../../docs/reference/operator-auth.md) and
`services/forge/.env.example`.

Forge keeps `agents.sqlite3` and `grid_prefs.sqlite` in `FORGE_DATA_DIR`
(default `<config dir>/db/forge`).

## Development

```bash
uv run pytest services/forge/tests -q
```

See [ContextForge architecture](../../docs/architecture/forge-service.md).

## Docker Compose

Build context: repo root (`.`). Image copies `packages/core` + `services/forge` only. Dependencies (`grid-view-spec[starlette]`, etc.) resolve from **PyPI** like a normal install — publish `grid-view-spec` before `docker compose build forge`.

```bash
export CU_PLATFORM_SECRET=...
docker compose --env-file infrastructure/docker/local-dev.env up -d forge
```

Dashboard: `http://127.0.0.1:8300/`
