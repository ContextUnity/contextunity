# ContextUnity Deployment

updated: 2026-02-14
status: active

## Quick Start

Use the unified infrastructure startup script:

```bash
# Start all shared services (Brain, Router, Worker)
./infrastructure/scripts/start_contextunity_services.sh services

# Start infrastructure + project-specific services
./infrastructure/scripts/start_contextunity_services.sh infrastructure <project>

# Start everything
./infrastructure/scripts/start_contextunity_services.sh all <project>

# Check status
./infrastructure/scripts/start_contextunity_services.sh status
```

## Standard Local Endpoints

| Service | Endpoint | Protocol |
|---------|----------|----------|
| Brain | `localhost:50051` | gRPC |
| Router | `localhost:50050` | gRPC |
| Worker | `localhost:50052` | gRPC |
| Commerce | `localhost:8000` | HTTP (Django) |
| View | `localhost:8080` | HTTP (Django) |
| Temporal UI | `localhost:8233` | HTTP |

## Service Dependencies

```
PostgreSQL ──── Brain ──── Router ──── Worker
     │                        │
     │                        ├── Shield (optional)
     │                        └── Zero (optional)
     │
Redis ──── Worker / Router / Commerce
     │
Temporal ──── Worker / Commerce
```

**Minimum viable stack:** PostgreSQL + Brain + Router

## Environment Configuration

Each service reads its own `.env` via its config module (pydantic-settings or `load_dotenv`).
Project `.env` is sourced by infrastructure scripts, not by service modules directly.

See `services/<name>/.env.example` for available variables:
- `services/brain/.env.example`
- `services/router/.env.example`
- `services/worker/.env.example`
- `packages/commerce/.env.example`
- `services/shield/.env.example`
- `services/zero/.env.example`

### Systemd Credentials (Production)

In production, critical secrets can be encrypted via `systemd-creds` instead of `.env`. Services use `_read_credential()` from `cu.core.config` which checks `CREDENTIALS_DIRECTORY` first, then falls back to env vars. See `docs/website/src/content/docs/infra/systemd.md` for details.

## Infrastructure Directory

```
infrastructure/
├── scripts/
│   └── start_contextunity_services.sh   # Unified service starter
├── ansible/
│   └── roles/cu_service/                # Service deployment role
│       ├── tasks/deploy_one.yml         # Per-service deploy + credstore
│       └── templates/service.j2         # Systemd unit template
├── docker/                               # Dockerfiles per service
└── .env.example                          # Infrastructure-level env vars
```

## Production Notes

- Services must read config through their own config entrypoints (no raw `os.environ`)
- cu.view is optional and runs separately
- Shield/Zero are optional — services degrade gracefully without them
- Temporal server is required only for Worker and Commerce workflows
- Shield admin tokens enable remote policy management without `SHIELD_MASTER_KEY`
- `systemd-creds` is recommended for all production secrets

## References

- Architecture: `docs/architecture.md`
- Security scope: `docs/website/src/content/docs/core/security-scope.md`
- Documentation index: `docs/README.md`
- Plans: `docs/plans/`

