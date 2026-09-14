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
| `contextunity local mcp` | Start the dedicated Forge MCP runtime over stdio |
| `contextunity local mcp --http` | Start the dedicated Forge MCP runtime over loopback HTTP |

`local up` never starts MCP. MCP lifecycle is selected only by `local mcp`.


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
binding. Use a local environment variable loaded through the existing
credential workflow. `--token` remains a process argument.

```bash
: "${CU_TOKEN:?Load an operator bearer through your credential workflow}"

contextunity memory engrams propose --input FILE --profile default --url HOST --token "$CU_TOKEN" --json
contextunity memory engrams curate --input FILE --profile default --url HOST --token "$CU_TOKEN" --json
contextunity memory engrams show --engram-id UUID --scope-mode exact --scope-path PATH --profile default --url HOST --token "$CU_TOKEN" --json
contextunity memory engrams list --limit N --profile default --url HOST --token "$CU_TOKEN" --json
contextunity memory engrams view --engram-id UUID --scope-mode exact --scope-path PATH --profile default --url HOST --token "$CU_TOKEN" --json
contextunity memory engrams focus --engram-id UUID --scope-mode exact --scope-path PATH --line-id LINE_ID --profile default --url HOST --token "$CU_TOKEN" --json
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

Current positive evidence accepts only manifest-backed `brain_cell` references.
`artifact` and every other deferred reference kind reject as unavailable. No
public terminal command exists for archive, reject, or Engram history.
CellEdge synchronization and automatic Router injection are not part of these
commands. Router's `brain_get_engram` is an explicit read operation, not
automatic injection. A static tool `SearchScope` only narrows the verified
tenant, user, and project authority; without one, Router uses tenant scope.
Path-level RLS remains deferred.

`view` returns Brain's servable parent-pinned View or freshly authorized
canonical Markdown. `focus` returns one View line or the same authorized
Markdown fallback. Neither command expands canonical sources locally.

### `contextunity brain consolidate` — Brain-owned consolidation operations

Brain owns request planning, the durable run ledger, and the sole Curator
write. Worker executes only the issued bounded activities and never receives
curation authority. The Brain `consolidation.enabled` gate and the Worker
`consolidation_cycle.enabled` gate both default to `false`; enabling one does
not enable the other.

```bash
contextunity brain consolidate trigger --input REQUEST.json --profile default --url HOST --token "$CU_TOKEN" --json
contextunity brain consolidate status --run-id UUID --profile default --url HOST --token "$CU_TOKEN" --json
contextunity brain consolidate explain --run-id UUID --profile default --url HOST --token "$CU_TOKEN" --json
```

`trigger --input` accepts a validated JSON
[`ConsolidationRequest`](../core/src/contextunity/core/consolidation.py). Its
`operation_id` replays only the identical request. `status` and `explain` use
the read-only `GetConsolidationRun` RPC and include `next_action`; they never
dispatch or resume work. Resume occurs only through an identical authenticated
`trigger`. Gate-off and insufficient evidence are successful `gate_off` or
`no_change` terminal outcomes and create neither a Worker job nor an Engram.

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
  mcp_port: 8301
  mcp_brain_port: 50151
  mcp_capacity_global: 12
  mcp_capacity_heavy: 5
  mcp_capacity_long_poll: 4
```

| Setting | Default | Effect |
|---------|---------|--------|
| `http_port` | 8300 | Dashboard (started with `local up` when `contextunity-forge` is installed) |
| `mcp_port` | 8301 | FastMCP HTTP bind on `127.0.0.1` |
| `mcp_brain_port` | 50151 | Dedicated loopback Brain subprocess for local MCP |
| `mcp_runtime_base_dir` | system temp | Base directory for the shared owned `0700` per-user MCP lease directory; `CU_FORGE_MCP_RUNTIME_BASE_DIR` overrides it |
| `mcp_capacity_global` | 12 | Aggregate in-flight tool calls across all stdio/HTTP Forge processes sharing the runtime; valid range `1..64` |
| `mcp_capacity_heavy` | 5 | Aggregate subprocess/static-proof calls; valid range `1..mcp_capacity_global` |
| `mcp_capacity_long_poll` | 4 | Aggregate workspace-event long-polls; valid range `1..mcp_capacity_global` |

Capacity is coordinated with crash-safe file locks in the shared runtime. An
over-limit call fails immediately with retryable `FORGE_MCP_CAPACITY`; it does
not close the initialized MCP connection. Borrowers with conflicting capacity
values are rejected before serving tools.

**Local MCP** is started explicitly through the CLI:

```bash
contextunity local mcp         # stdio (default)
contextunity local mcp --http  # HTTP on loopback :8301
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
