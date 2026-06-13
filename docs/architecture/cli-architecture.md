# ContextUnity CLI Architecture

This document describes the design, directory layout, and contract invariants of the ContextUnity CLI (`packages/cli`).

## Role & Layout
The CLI package is the **unified developer entry point** for the ContextUnity platform. It orchestrates local services, manages configuration, and provides data migration/validation tools.

* **Package**: `contextunity-cli` (`contextunity.cli` namespace)
* **Entry point**: `contextunity` binary (via `pyproject.toml [project.scripts]`)
* **Framework**: [Typer](https://typer.tiangolo.com/) + [Rich](https://rich.readthedocs.io/)

```
packages/cli/src/contextunity/cli/
├── __init__.py              # __version__ only
├── main.py                  # Typer app + all commands
│   ├── app                  # Root Typer app
│   ├── local_app            # contextunity local ... sub-app
│   ├── up()                 # Reads cli.yaml → resolves target → delegates
│   ├── local_up_command     # Calls LocalSupervisor.run_forever()
│   ├── local_brain_export   # Export SQLite → Portable Archive v1
│   ├── local_brain_validate # Validate archive before import
│   ├── local_create_view_admin  # Django createsuperuser
│   ├── status()             # Redis service discovery
│   └── version()            # Print __version__
├── local_supervisor.py      # LocalSupervisor class
│   ├── start_grpc_servers() # Brain + Router + Worker (async)
│   ├── start_view_service() # Django subprocess on :8300
│   └── shutdown()           # Graceful: terminate + stop(grace=3)
└── commands/
    └── config.py            # config init / config show
        ├── config_init()    # Creates YAML skeleton in ~/.contextunity
        └── config_show()    # Prints resolved paths + found configs
```

---

## Related documentation

- [Operator authentication](../reference/operator-auth.md) — credentials file, local/remote login, Forge bootstrap
- [CLI package README](../../packages/cli/README.md)

All three service factories follow the same naming pattern: `<package>.local` with a `create_local_<service>()` function.

| Service | Import path | Function |
|---------|-------------|----------|
| Brain   | `contextunity.brain.service.local` | `create_local_brain()` |
| Router  | `contextunity.router.service.local` | `create_local_router()` |
| Worker  | `contextunity.worker.local` | `create_local_worker()` |

---

## Command Architecture & Flows

### 1. Execution Flow for `contextunity up`

```
User runs: contextunity up
  ↓
main_callback(--config-dir) → sets CU_CONFIG_DIR env
  ↓
up() → reads contextunity.yml via load_service_config("contextunity", fallback_dirs=CLI_DIRS)
  ↓ target == "local"
local_up_command() → asyncio.run(LocalSupervisor().run_forever())
  ↓
LocalSupervisor:
  1. create_local_brain()  → SQLite-backed gRPC Brain (port 50051)
  2. create_local_router() → LangGraph-backed gRPC Router (port 50052)
  3. create_local_worker() → Huey-backed gRPC Worker (port 50053)
  4. subprocess: ContextForge HTTP on :8300 (`CU_FORGE_BOOTSTRAP_BEARER` from CLI)
  5. optional subprocess: ContextForge MCP HTTP on :8301 when `forge.mcp_enabled`
  6. await SIGINT/SIGTERM → graceful shutdown
```

### 2. Execution Flow for `contextunity local brain-export`

```
User runs: contextunity local brain-export -t my-tenant
  ↓
local_brain_export(output, tenant, db_path)
  ↓
SqliteVecStorageBackend(db_path) → opens SQLite file
  ↓
BrainPortableArchiveWriter(output_dir).export(store, tenant_ids)
  ↓
Writes: manifest.json + records.jsonl + embeddings.jsonl
  ↓
Prints summary: tenants, record counts per type
```

### 3. Execution Flow for `contextunity local brain-validate`

```
User runs: contextunity local brain-validate ./brain-export-v1
  ↓
BrainPortableArchiveReader(archive_path).validate()
  ↓ errors?
  ├── errors → prints list, exit(1)
  └── clean  → prints manifest summary
```

---

## Dependencies & Imports Rule

### Lazy Import Rule
To keep CLI commands responsive and avoid dependency bloat or load failures when specific services aren't installed, **all heavy imports (`brain`, `router`, `worker`, `view`) MUST be imported lazily inside specific command handlers**. Top-level imports in CLI command definition files are strictly restricted to lightweight frameworks (like `typer` and `rich`) and core settings.

```python
# ✅ Correct: lazy imports inside command functions
@app.command()
def brain_export():
    from contextunity.brain.storage.portable import BrainPortableArchiveWriter

# ❌ Wrong: top-level imports of heavy dependencies
from contextunity.brain.storage.portable import BrainPortableArchiveWriter  # at module level
```

| Dependency | Usage |
|-----------|-------|
| `contextunity.core.config` | Read YAML configs, `get_env()` |
| `contextunity.core.exceptions` | `ConfigurationError` |
| `contextunity.core.discovery` | `discover_services()` for `status` |
| `contextunity.brain.storage.portable` | Archive writer/reader for `brain-export`/`brain-validate` |
| `contextunity.brain.storage.sqlite` | `SqliteVecStorageBackend` for local DB |
| `contextunity.brain.service.local` | `create_local_brain()` factory |
| `contextunity.router.service.local` | `create_local_router()` factory |
| `contextunity.worker.local` | `create_local_worker()` factory |

---

## Always-On CLI Invariants

1. **No Business Logic in CLI**: CLI commands must act only as thin orchestration wrappers. Do not embed domain business logic here.
2. **Lazy Import Pattern**: As documented above, keep the CLI boot path fast and lightweight.
3. **No Direct Database Queries**: Never execute raw SQL queries from the CLI. Always delegate to the appropriate storage abstractions (`SqliteVecStorageBackend` or `BrainPortableArchiveWriter`).
4. **Configuration Safety**: All settings and paths must go through `contextunity.core.config`. No bare `os.getenv()`.
5. **CLI Size Constraints**: Command definition modules (e.g. `main.py`) must remain under 400 lines. If a command handler grows, delegate to CLI subcommands in `commands/`.
6. **Fail-Closed Target Resolution**: Unresolved targets (such as unregistered `stack:*` patterns) must crash explicitly. Never silently fall back to defaults.
7. **Blueprint Config Key Priority**: Always check `cli.default_target` in `contextunity.yml` rather than `cli.default_up_target` to determine execution behavior.
