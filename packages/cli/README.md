# ContextUnity CLI

> **`contextunity`** — unified entry point for the local ContextUnity platform.

## Overview

The CLI package orchestrates all core services (Brain, Router, Worker, View) in a single process for local development. It also provides data management commands for the local Brain storage backend.

**Entry point**: `contextunity` (installed via `[project.scripts]` in `pyproject.toml`).

## Command Reference

### Top-level

| Command | Description |
|---------|-------------|
| `contextunity up` | Start the local platform (resolves target from `contextunity.yml`) |
| `contextunity status` | Check running services + external Shield/Zero probes |
| `contextunity version` | Show CLI version |

### `contextunity local` — Local platform management

| Command | Description |
|---------|-------------|
| `contextunity local up` | Start Brain + Router + Worker (gRPC) + View (Django) in-process |
| `contextunity local brain-export` | Export local Brain data to Portable Archive v1 |
| `contextunity local brain-validate` | Validate a portable archive before import |
| `contextunity local create-view-admin` | Create Django admin superuser for View dashboard |

#### `brain-export` options

```
--output, -o    Output directory (default: ./brain-export-v1)
--tenant, -t    Tenant IDs to export, repeatable (default: ["default"])
--db-path       Path to SQLite brain database (default: ~/.contextunity/brain_local.sqlite3)
```

#### `brain-validate` arguments

```
ARCHIVE    Path to the portable archive directory (required)
```

### `contextunity config` — Configuration management

| Command | Description |
|---------|-------------|
| `contextunity config init` | Create config skeleton in `~/.contextunity` |
| `contextunity config init --yes` | Overwrite existing `contextunity.yml` and `.env` without prompts |
| `contextunity config show` | Show resolved config paths, external service status, and masked security values |
| `contextunity config show --show-secrets` | Show full (unmasked) security values |

`config show` supports `--json` for machine-readable output.

## Architecture

```
contextunity.cli
├── main.py               # Typer app, all command definitions
├── local_supervisor.py   # LocalSupervisor — lifecycle orchestrator
└── commands/
    └── config.py         # config init / config show
```

### How `contextunity up` works

1. Reads `contextunity.yml` via `load_service_config("contextunity", fallback_dirs=CLI_DIRS)`
2. Resolves `cli.default_target` — currently only `local` is supported; `stack:*` targets fail closed
3. Delegates to `LocalSupervisor.run_forever()`

### How `LocalSupervisor` works

```
LocalSupervisor.run_forever()
  ├── Sets CU_LOCAL_MODE=1
  ├── Applies runtime overrides from CLI config (Redis, Shield, Zero)
  ├── Prints external service probe status (if configured)
  ├── start_grpc_servers()
  │   ├── create_local_brain()   → gRPC server :50051 (SQLite backend)
  │   ├── create_local_router()  → gRPC server :50050
  │   └── create_local_worker()  → gRPC server :50052 (Huey/SQLite)
  ├── start_view_service()
  │   └── subprocess: Django runserver :8300
  └── await shutdown_event (Ctrl+C / SIGTERM)
      └── shutdown(): terminate Django, stop gRPC (grace=3s)
```

Service factory paths:

| Service | Factory | Port |
|---------|---------|------|
| Brain | `contextunity.brain.service.local.create_local_brain()` | 50051 |
| Router | `contextunity.router.service.local.create_local_router()` | 50050 |
| Worker | `contextunity.worker.local.create_local_worker()` | 50052 |
| View | Django subprocess | 8300 |

### How `brain-export` works

```
brain-export
  ├── Opens SQLite database at --db-path
  ├── Creates SqliteVecStorageBackend (no Postgres required)
  ├── BrainPortableArchiveWriter.export(store, tenant_ids)
  │   ├── Exports: blackboard, taxonomy, traces, episodes, facts, graph
  │   ├── Exports embeddings (episode + node vectors)
  │   └── Writes manifest.json + records.jsonl + embeddings.jsonl
  └── Prints manifest summary
```

The archive format is documented in `docs/plans/brain/high_sqlite_vec_backend_parity_export.md`.

## Configuration

The CLI uses the same `load_service_config` factory as all services, with its own `fallback_dirs`:

```
CLI search:  CU_CONFIG_DIR  →  CWD/.contextunity/  →  ~/.contextunity/  →  /etc/contextunity/
Services:    CU_CONFIG_DIR  →  CWD/                  →  /etc/contextunity/
```

In production, Ansible deploys config to the service CWD (`/opt/contextunity/{svc}/{svc}.yml`), so it resolves at the CWD step. `/etc/contextunity/` is a last-resort fallback.

`CU_CONFIG_DIR` overrides the search chain for both CLI and services.

| File | Purpose |
|------|---------|
| `contextunity.yml` | Platform defaults + per-service sections (CLI only) |
| `brain.yml` | Service-specific override (overrides contextunity.yml) |
| `router.yml` | Service-specific override |
| `worker.yml` | Service-specific override |

Generate skeleton: `contextunity config init`

### External Service Wiring

`contextunity.yml` supports optional external service sections:

```yaml
shield:
  enabled: false
  url: localhost:50054

zero:
  enabled: false
  url: localhost:50053
```

- If `url` is set, CLI forwards it to local services via `CU_SHIELD_GRPC_URL` and `CU_ZERO_GRPC_URL`.
- Startup/status perform TCP reachability probes and print results.
- Credential fragments in endpoint strings are masked in CLI/TUI output by default.

## Dependencies

```toml
contextunity-core     # Config, exceptions, logging, discovery
contextunity-brain    # Storage backends (SQLite, Postgres)
contextunity-router   # LangGraph agents, RAG
contextunity-worker   # Temporal/Huey workflows
contextunity-view     # Django admin UI
typer >= 0.12.0       # CLI framework
rich >= 13.7.0        # Terminal output formatting
```

## When NOT to use

- **Production** — use systemd/Docker with individual services
- **Multi-machine** — services need separate hosts with gRPC
- **CI/CD** — use individual service packages directly
