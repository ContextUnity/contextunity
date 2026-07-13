# ContextUnity CLI

> **`contextunity`** — unified entry point for the local ContextUnity platform.

## Overview

The CLI package orchestrates core services (Brain, Router, Worker, Forge) for local development. It also provides data management commands for the local Brain storage backend.

**Entry point**: `contextunity` (installed via `[project.scripts]` in `pyproject.toml`).

## Command Reference

### Top-level

| Command | Description |
|---------|-------------|
| `contextunity up` | Start the local platform (resolves target from `contextunity.yml`) |
| `contextunity status` | Check running services + external Shield probes |
| `contextunity version` | Show CLI version |

### `contextunity local` — Local platform management

| Command | Description |
|---------|-------------|
| `contextunity local up` | Start Brain + Router + Worker (gRPC) + Forge (HTTP dashboard) |
| `contextunity local brain-export` | Export local Brain data to the current Portable Archive format |
| `contextunity local brain-validate` | Validate a portable archive before import |

Forge MCP is **not** a separate CLI flag — enable it in config (`forge.mcp_enabled: true`).

#### `brain-export` options

```
--output, -o    Output directory (default: ./brain-export)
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
├── local/supervisor.py   # LocalSupervisor — lifecycle orchestrator
├── local/forge.py        # Forge HTTP + optional MCP subprocesses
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
  ├── Sets CU_LOCAL_MODE=1 (infra wiring — does NOT disable Forge auth)
  ├── Applies runtime overrides from CLI config (Redis, Shield)
  ├── Prints external service probe status (if configured)
  ├── start_grpc_servers()
  │   ├── create_local_brain()   → gRPC :50051 (SQLite backend)
  │   ├── create_local_router()  → gRPC :50050
  │   └── create_local_worker()  → gRPC :50052 (Huey/SQLite)
  ├── start_forge_service()
  │   └── subprocess: ContextForge HTTP :8300
  ├── start_forge_mcp_service()   [when forge.mcp_enabled]
  │   └── subprocess: ContextForge MCP HTTP :8301 (127.0.0.1)
  └── await shutdown_event (Ctrl+C / SIGTERM)
      └── shutdown(): terminate subprocesses, stop gRPC (grace=3s)
```

Service factory paths:

| Service | Factory / command | Port |
|---------|-------------------|------|
| Brain | `contextunity.brain.service.local.create_local_brain()` | 50051 |
| Router | `contextunity.router.service.local.create_local_router()` | 50050 |
| Worker | `contextunity.worker.local.create_local_worker()` | 50052 |
| Forge HTTP | `python -m contextunity.forge` | 8300 |
| Forge MCP | `python -m contextunity.forge mcp --http` | 8301 (optional) |

### Operator authentication

See [docs/reference/operator-auth.md](../../docs/reference/operator-auth.md) for the full contract.

Quick start:

```bash
contextunity local init          # config + local auth login
contextunity local auth login    # profile=local, admin:all, 24h TTL
contextunity local up            # requires local credentials
```

Embedding enrichment is optional in PATH L. To enable local BrainCell vectors,
install the local vector extra, enable the Brain/Worker embedding gates, then run
the stack. The pinned ONNX model downloads lazily on the first accepted embedding job.

```bash
uv sync --package contextunity-cli --extra local-vectors
export CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED=true
export WORKER_EMBEDDING_ENRICHMENT_ENABLED=true
export WORKER_TENANTS=<project-tenant>,_doc
contextunity local up
```

### DEV_MODE (hot-reload only)

Set in repo `.env` (created by `contextunity config init` or `contextunity local init`):

```bash
DEV_MODE=true
CU_PROJECT_SECRET=...   # required for local auth login
```

| `DEV_MODE` | Effect |
|------------|--------|
| `true` | File watcher restarts services on code changes (`local up` and `local up --tui`) |
| `false` / unset | No hot-reload (safe when CLI is installed as a package) |

Forge dashboard auth: CLI passes operator bearer to Forge on `local up`. Run `contextunity local auth login` first (`CU_PROJECT_SECRET` required for mint on CLI side only).

### How `brain-export` works

```
brain-export
  ├── Opens SQLite database at --db-path
  ├── Creates SqliteBrainStore (no Postgres required)
  ├── BrainPortableArchiveWriter.export(store, tenant_ids)
  │   ├── Exports: blackboard, taxonomy, traces, episodes, facts, graph
  │   ├── Exports embeddings (episode + node vectors)
  │   └── Writes manifest.json + records.jsonl + embeddings.jsonl
  └── Prints manifest summary
```

The archive format is documented in [`planner/plans/complete/brain/H-brain-sqlite-vec-brain-backend-parity-and-export.md`](../../../planner/plans/complete/brain/H-brain-sqlite-vec-brain-backend-parity-and-export.md).

## Configuration

The CLI uses the same `load_service_config` factory as all services, with its own `fallback_dirs`:

```
CLI search:  CU_CONFIG_DIR  →  CWD/.contextunity/  →  ~/.contextunity/  →  /etc/contextunity/
Services:    CU_CONFIG_DIR  →  CWD/                  →  /etc/contextunity/
```

Generate skeleton: `contextunity config init`

### Forge section (`contextunity.yml`)

```yaml
forge:
  http_port: 8300
  mcp_port: 8301
  mcp_enabled: false   # set true to start MCP with local up
```

| Setting | Default | Effect |
|---------|---------|--------|
| `http_port` | 8300 | Dashboard (started with `local up` when `contextunity-forge` is installed) |
| `mcp_port` | 8301 | FastMCP HTTP bind on `127.0.0.1` |
| `mcp_enabled` | `false` | When `true`, CLI spawns a second Forge subprocess for MCP |

**stdio MCP** (Cursor IDE) is not started by CLI — run manually from `services/forge/`:

```bash
mise run mcp          # stdio (default)
mise run mcp -- --http  # HTTP on :8301 (needs CU_FORGE_MCP_BEARER)
```

### External Service Wiring

```yaml
shield:
  enabled: false
  url: localhost:50054
```

- If `enabled: true`, CLI forwards `CU_SHIELD_GRPC_URL` to local services.
- Startup/status perform TCP reachability probes and print results.

## Dependencies

```toml
contextunity-core     # Config, exceptions, logging, discovery
contextunity-brain    # Storage backends (SQLite, Postgres)
contextunity-router   # LangGraph agents, RAG
contextunity-worker   # Temporal/Huey workflows
contextunity-forge    # ContextForge dashboard + MCP
typer >= 0.12.0       # CLI framework
rich >= 13.7.0        # Terminal output formatting
```

Monorepo dev install: `uv sync` from repo root (includes all workspace packages).

## When NOT to use

- **Production** — use systemd/Docker with individual services
- **Multi-machine** — services need separate hosts with gRPC
- **CI/CD** — use individual service packages directly
