---
title: "ContextUnity CLI"
doc_type: guide
---

# ContextUnity CLI

> **`contextunity`** — unified entry point for the local ContextUnity platform.
>
> **Canonical architecture & invariants:** [CLI architecture](../../docs/architecture/cli-architecture.md).

## Overview

The CLI package orchestrates locally managed core services (Brain, Router, Worker, and Forge), probes optional external Shield integration when configured, and provides typed remote administration commands.

**Entry point**: `contextunity` (installed via `[project.scripts]` in `pyproject.toml`).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`app`](src/contextunity/cli/main.py) | Root Typer CLI dispatching local and service-backed commands |
| [`get_cli_config`](src/contextunity/cli/config.py) | Network-free `CliConfig` loader |
| [`LocalSupervisor`](src/contextunity/cli/local/supervisor.py) | Foreground local service process-group supervisor |
| [`UserSystemdManager`](src/contextunity/cli/local/systemd.py) | Profile-scoped `systemd --user` unit manager |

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

### `contextunity config` — Configuration management

| Command | Description |
|---------|-------------|
| `contextunity config init` | Create config skeleton in `~/.contextunity` |
| `contextunity config init --yes` | Overwrite existing `contextunity.yml` and `.env` without prompts |
| `contextunity config show` | Show resolved config paths, external service status, and masked security values |
| `contextunity config show --show-secrets` | Show full (unmasked) security values |

`config show` supports `--json` for machine-readable output.

### `contextunity memory engrams` — Curated Engram operator commands

The Brain `engrams.enabled` gate defaults to `false`. Propose and curate require
`brain:write` and `admin:write`; show and list
require `brain:read`. Brain verifies the bearer tenant, user, and project
binding. Export `CU_TOKEN` through the existing credential workflow, or pass
`--token-file PATH` (`-` reads stdin) to keep the bearer out of process
arguments.

```bash
: "${CU_TOKEN:?Load an operator bearer through your credential workflow}"

contextunity memory engrams propose --input FILE --profile remote --url HOST --json
contextunity memory engrams curate --input FILE --profile remote --url HOST --json
contextunity memory engrams show --engram-id UUID --scope-mode exact --scope-path PATH --profile remote --url HOST --json
contextunity memory engrams list --limit N --profile remote --url HOST --json
contextunity memory engrams view --engram-id UUID --scope-mode exact --scope-path PATH --profile remote --url HOST --json
contextunity memory engrams focus --engram-id UUID --scope-mode exact --scope-path PATH --line-id LINE_ID --profile remote --url HOST --json
contextunity memory engrams edges create --input FILE --profile remote --url HOST --json
contextunity memory engrams edges revise --input FILE --profile remote --url HOST --json
contextunity memory engrams edges inspect --tenant TENANT --cell-id UUID --max-hops 1 --limit 100 --profile remote --url HOST --json
```

`propose --input` accepts a validated JSON
[`ProposeEngramInput`](../core/src/contextunity/core/engrams.py) file, creates
a `draft` with `review_required` eligibility, and prints only the draft
identity, revision, kind, materialization state, and governance state.
`curate --input` accepts a validated JSON
[`EngramCommand`](../core/src/contextunity/core/engrams.py) file. Both input
commands apply a 1 MiB local file guard. The curation `operation_id` retries
only with the same request digest. A correction supplies `previous_engram_id`
and `expected_revision`. The server derives effective confidence, caps manual
effective confidence at `0.5`, retains submitted confidence, and returns only
eligible `active`/`provisional` records.

`edges create --input` and `edges revise --input` accept validated JSON
[`CreateCellEdgesInput`](../core/src/contextunity/core/_cell_edge_models.py) and
[`ReviseCellEdgesInput`](../core/src/contextunity/core/_cell_edge_models.py)
batches under the same 1 MiB guard. Each batch is atomic: a rejected batch
prints the typed result and exits `1`, and a revision names its expected head.
`edges inspect` lists current CellEdge revisions around each repeatable
`--cell-id`. These commands use the Brain `cell_edges.enabled` gate (default
`false`); create and revise require `brain:write`, inspect requires
`brain:read`.

Engram evidence accepts the reference kinds listed in
[Curated Engrams](../../services/brain/README.md#curated-engrams). No
public terminal command exists for archive, reject, or Engram history.
CellEdge synchronization and automatic Router injection are not part of these
commands. Router's `brain_get_engram` is an explicit read operation, not
automatic injection. A static tool `SearchScope` only narrows the verified
tenant, user, and project authority; without one, Router uses tenant scope.
Path-level RLS remains deferred.

`view` returns Brain's servable parent-pinned View or freshly authorized
canonical Markdown. `focus` returns one View line or the same authorized
Markdown fallback. Neither command expands canonical sources locally.

## Architecture

```
contextunity.cli
├── main.py               # Typer app, all command definitions
├── local/supervisor.py   # LocalSupervisor — lifecycle orchestrator
├── local/forge.py        # Forge HTTP dashboard subprocess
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
  ├── Activates local posture in the CLI-owned process assembly
  ├── Applies runtime overrides from CLI config (Redis, Shield)
  ├── Prints external service probe status (if configured)
  ├── start_grpc_servers()
  │   ├── create_local_brain()   → gRPC :50051 (SQLite backend)
  │   ├── create_local_router()  → gRPC :50050
  │   └── create_local_worker()  → gRPC :50052 (Huey/SQLite)
  ├── start_forge_service()
  │   └── subprocess: ContextForge HTTP :8300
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

### Operator authentication

See [docs/reference/operator-auth.md](../../docs/reference/operator-auth.md) for the full contract.

Quick start:

```bash
contextunity local init          # config + local auth login
contextunity local auth login    # profile=local, admin:all, 24h TTL
contextunity local up            # requires local credentials
```

Embedding enrichment is an explicit opt-in in PATH L; while it is off, retrieval
is exact and lexical. `contextunity-cli` already installs the ONNX and sqlite-vec
extras. To queue embedding jobs, enable the Brain/Worker embedding gates, then run
the stack. Local runs do not schedule those jobs; `contextworker embedding-enrichment`
runs one sweep (see [Worker operations](../../docs/runbooks/worker-operations.md)).
The pinned ONNX model downloads lazily on the first accepted embedding job.

```bash
export CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED=true
export WORKER_EMBEDDING_ENRICHMENT_ENABLED=true
export WORKER_TENANTS=<project-tenant>
contextunity local up
```

### DEV_MODE (hot-reload only)

Set in repo `.env` (created by `contextunity config init` or `contextunity local init`):

```bash
DEV_MODE=true
CU_PLATFORM_SECRET=...  # generated by local init; required for local auth login
```

| `DEV_MODE` | Effect |
|------------|--------|
| `true` | File watcher restarts the foreground services started by `local up` on code changes |
| `false` / unset | No hot-reload (safe when CLI is installed as a package) |

Forge dashboard auth: CLI ensures an operator bearer and passes it to Forge on
`local up`. `CU_PLATFORM_SECRET` is the local platform mint/verifier root.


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
```

| Setting | Default | Effect |
|---------|---------|--------|
| `http_port` | 8300 | Dashboard (started with `local up` when `contextunity-forge` is installed) |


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
contextunity-forge    # ContextForge dashboard and operational CLI
typer >= 0.12.0       # CLI framework
rich >= 13.7.0        # Terminal output formatting
```

Monorepo dev install: `uv sync` from repo root (includes all workspace packages).

## When NOT to use

- **Production** — use systemd/Docker with individual services
- **Multi-machine** — services need separate hosts with gRPC
- **CI/CD** — use individual service packages directly
