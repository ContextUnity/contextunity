# ContextForge

Consolidated operator observability UI, operational CLI, and bounded documentation/local-evidence MCP.

Authoritative plan (complete): [planner/plans/complete/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md](../../../planner/plans/complete/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)

Architecture: [docs/architecture/forge-service.md](../../docs/architecture/forge-service.md)

## Auth (local)

```bash
contextunity local auth login
contextunity local up    # sets bearer + local HMAC verifier env for Forge background clients
```

Open `/login/` and paste the operator bearer to start a browser session. The
process bearer never authenticates an unauthenticated HTTP request.

Standalone — see [docs/reference/operator-auth.md](../../docs/reference/operator-auth.md) and
`services/forge/.env.example`.

## Development

```bash
uv run pytest services/forge/tests -q
```

See [docs/runbooks/forge-provisioning.md](../../docs/runbooks/forge-provisioning.md).

## Docker Compose

Build context: repo root (`.`). Image copies `packages/core` + `services/forge` only. Dependencies (`grid-view-spec[starlette]`, etc.) resolve from **PyPI** like a normal install — publish `grid-view-spec` before `docker compose build forge`.

```bash
export CU_PLATFORM_SECRET=...
export CU_FORGE_BOOTSTRAP_BEARER=...
docker compose up -d forge
```

Dashboard: `http://127.0.0.1:8300/`
