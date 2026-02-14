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
- `services/contextbrain/.env.example`
- `services/contextrouter/.env.example`
- `services/contextworker/.env.example`
- `services/contextcommerce/.env.example`
- `services/contextshield/.env.example`
- `services/contextzero/.env.example`

## Infrastructure Directory

```
infrastructure/
├── scripts/
│   └── start_contextunity_services.sh   # Unified service starter
├── docker/                               # Dockerfiles per service
└── .env.example                          # Infrastructure-level env vars
```

## Production Notes

- Services must read config through their own config entrypoints (no raw `os.environ`)
- ContextView is optional and runs separately
- Shield/Zero are optional — services degrade gracefully without them
- Temporal server is required only for Worker and Commerce workflows

## References

- Architecture: `docs/architecture.md`
- Projects: `docs/projects.md`
- Security: `docs/security_architecture.md`
- Plans: `plans/readme.md`
