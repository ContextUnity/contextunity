# ContextUnity Deployment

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
| ContextForge | `localhost:8300` | HTTP (Starlette) |
| Extensions and projects (for example `contextunity-ext-commerce`) | project-specific | Host HTTP app + federated tools |
| Temporal UI | `localhost:8233` | HTTP |

### Project-aware Brain and Worker auth

Brain and Worker resolve their shared project identity and Shield selection from
the validated project manifest, not from a parallel auth-mode or project-id
environment switch. For Compose, mount it read-only with the checked-in override:

```bash
CU_MANIFEST_PATH=/absolute/path/contextunity.project.yaml \
  docker compose -f docker-compose.yml \
    -f infrastructure/docker/compose.project-manifest.yml up -d brain worker
```

The base Compose topology without this override is the HMAC/dev placement and
does not claim a manifest-backed Brain-to-Worker Consolidation identity.

## Service Dependencies

```text
PostgreSQL (one instance, multi-DB)
  ├── contextunity          → Brain data
  ├── temporal              → Temporal server
  └── temporal_visibility   → Temporal visibility
         │
         ├── Brain ---- Router ---- Worker (gRPC facade)
         │                  |
         │                  +-- Shield (optional)
         │                  +-- Federated project tool streams
         │
         ├── Temporal ---- Worker (in-process pollers when WORKER_ENGINE=temporal)
         └── Redis ---- Brain / Router / Worker / Shield (discovery, registration state)

Shield ---- SQLite PKI database (SHIELD_DB_PATH)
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

Service config loads the YAML file from the config directory, then the nearest
`.env` (working directory or a parent, never overriding already-set variables),
then systemd credentials and env vars. Infrastructure scripts source a project
`.env` before starting each process. The complete variable list is the
[environment reference](../docs/environment.md).

Per-service examples:

- `services/brain/.env.example`
- `services/router/.env.example`
- `services/worker/.env.example`
- `services/shield/.env.example`
- `services/forge/.env.example`

Extensions ship their own env examples in their repositories (for example
`contextunity-ext-commerce`).

### Systemd Credentials (Production)

In production, critical secrets can be encrypted via `systemd-creds`. Services
use `read_credential()` from `contextunity.core.config`, which reads
`$CREDENTIALS_DIRECTORY/<name>` first and then falls back to the matching
upper-case env var.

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
├── docker/
├── pulumi/
└── .env.services.example
```

## Production Notes

- Services must read config through their own config entrypoints; do not read raw `os.environ` in service code.
- ContextForge is optional and runs separately.
- Shield is optional: with an empty `CU_SHIELD_GRPC_URL`, token signing uses the
  HMAC backend keyed by `CU_PLATFORM_SECRET`.
- Temporal server is required only for Worker with `WORKER_ENGINE=temporal`.
- The Ansible `temporal` role binds the frontend to `temporal_bind_ip` (the
  host's inventory address), installs the pinned, checksum-verified
  `temporal_cli_version`, and the `common` role limits TCP 7233 to `cu_app`
  hosts and TCP 5432 to `cu_app`/`cu_data` hosts with per-host ufw rules
  (see [Ansible README](ansible/README.md#temporal-and-internal-firewall)).
- Known limitation: Ansible-deployed Temporal runs `temporal server start-dev`
  without TLS or client authentication and keeps workflow state in memory.
  Network reachability is the only boundary for starting or signalling
  workflows. Worker accepts `TEMPORAL_TLS_*` settings for a TLS-enabled
  frontend that this deployment does not provide.
- `systemd-creds` is recommended for production secrets.

## Brain schema

The Brain PostgreSQL schema is the single canonical Alembic revision
`0001_brain_v1_canonical`, applied with `alembic -c alembic.ini upgrade head`
from `services/brain/` (the Compose `brain-migrate` service runs the same
command). Deploy and restart never migrate data.

## References

- Architecture: [docs/architecture/index.md](../docs/architecture/index.md)
- Security model: [docs/architecture/security-model.md](../docs/architecture/security-model.md)
- Local/production parity: [docs/architecture/local-prod-parity.md](../docs/architecture/local-prod-parity.md)
- Ansible runbook: [docs/runbooks/ansible-deployment.md](../docs/runbooks/ansible-deployment.md)
