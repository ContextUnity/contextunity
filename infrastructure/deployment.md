# ContextUnity Deployment

updated: 2026-06-25
status: active

## Quick Start

Use the unified infrastructure startup script from the repo root:

```bash
# Start shared services (Brain, Router, Worker)
./infrastructure/scripts/start_contextunity_services.sh services

# Start infrastructure for one project
./infrastructure/scripts/start_contextunity_services.sh infrastructure <project>

# Start services + infrastructure for one project
./infrastructure/scripts/start_contextunity_services.sh all <project>

# Optional dashboard
./infrastructure/scripts/start_contextunity_services.sh forge

# Check status
./infrastructure/scripts/start_contextunity_services.sh status
```

`view` is still accepted by the script only as a deprecated alias for `forge`.

## Standard Local Endpoints

| Service | Endpoint | Protocol |
|---------|----------|----------|
| Brain | `localhost:50051` | gRPC |
| Router | `localhost:50050` | gRPC |
| Worker | `localhost:50052` | gRPC |
| Shield | `localhost:50054` | gRPC |

### Project-aware Worker auth

Worker resolves project identity and Shield selection from the validated
project manifest, not from a parallel auth-mode or project-id environment
switch. For Compose, mount it read-only with the checked-in override:

```bash
CU_MANIFEST_PATH=/absolute/path/contextunity.project.yaml \
  docker compose -f docker-compose.yml \
    -f infrastructure/docker/compose.project-manifest.yml up -d worker
```

The base Compose topology without this override is the HMAC/dev placement and
does not claim a Shield-backed autonomous Worker identity.
| ContextForge | `localhost:8300` | HTTP (Starlette) |
| ContextForge MCP | `localhost:8301` | FastMCP HTTP/SSE |
| Commerce | project-specific | HTTP (Django) + federated tools |
| Temporal UI | `localhost:8233` | HTTP |

## Service Dependencies

```text
PostgreSQL (one instance, multi-DB)
  ├── contextunity          → Brain / Worker / Shield app data
  ├── temporal              → Temporal server
  └── temporal_visibility   → Temporal visibility
         │
         ├── Brain ---- Router ---- Worker (gRPC facade)
         │                  |
         │                  +-- Shield (optional)
         │                  +-- Federated project tool streams
         │
         ├── Temporal ---- Worker (in-process pollers) / Commerce
         └── Redis ---- Worker / Router / Commerce

Forge ---- Brain Admin gRPC / local AgentStore
```

**Two local placements**

| Placement | How | Backends |
|-----------|-----|----------|
| PATH L | `contextunity local up` / CLI | SQLite, Huey — no Temporal required |
| PATH T | `docker compose up` (this repo) | Postgres + Redis + Temporal — prod-like |

**Minimum viable stack:** PostgreSQL + Brain + Router.
**PATH T Worker proof:** Temporal + single `worker` container (gRPC API + in-process Temporal pollers when `WORKER_ENGINE=temporal`).

Embedding consume remains fail-closed in compose. Before a PATH T proof, set both
`WORKER_EMBEDDING_ENRICHMENT_ENABLED=true` and
`CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED=true`, configure an actual Brain embedder,
and set `WORKER_TENANTS` to the tenant(s) under test.

## Environment Configuration

Each service reads its own `.env` via its config module. Project `.env` is sourced by infrastructure scripts, not by service modules directly.

See `services/<name>/.env.example` for shared service variables:

- `services/brain/.env.example`
- `services/router/.env.example`
- `services/worker/.env.example`
- `services/shield/.env.example`
- `services/forge/.env.example`

Domain extensions may also ship project-specific env examples, for example `extensions/commerce/.env.example` when present in a deployment checkout.

### Systemd Credentials (Production)

In production, critical secrets can be encrypted via `systemd-creds` instead of `.env`. Services use `_read_credential()` from `contextunity.core.config`, which checks `CREDENTIALS_DIRECTORY` first and then falls back to env vars. See `website/src/content/docs/infra/systemd.md`.

## Infrastructure Directory

```text
infrastructure/
├── scripts/
│   ├── deploy.sh
│   └── start_contextunity_services.sh
├── ansible/
│   ├── deploy.sh
│   ├── inventory/
│   ├── playbooks/
│   └── roles/
├── pulumi/
└── .env.services.example
```

## Production Notes

- Services must read config through their own config entrypoints; do not read raw `os.environ` in service code.
- ContextForge is optional and runs separately.
- Shield is optional; services degrade gracefully without it.
- Temporal server is required only for Worker and Commerce workflows.
- Shield admin tokens enable remote policy management without `SHIELD_MASTER_KEY`.
- `systemd-creds` is recommended for production secrets.

## References

- Architecture: `../architecture.md`
- Security scope: `../website/src/content/docs/core/security-scope.md`
- Website docs: `../website/src/content/docs/`
- Plans: `../../planner/plans/`
