# AGENTS.md — ContextUnity CLI

## Purpose

The CLI package (`packages/cli`) is the **unified developer entry point** for the ContextUnity platform. It orchestrates local services, manages configuration, and provides data migration tools.

**Package**: `contextunity-cli` (`contextunity.cli` namespace)
**Entry point**: `contextunity` binary (via `pyproject.toml [project.scripts]`)
**Framework**: [Typer](https://typer.tiangolo.com/) + [Rich](https://rich.readthedocs.io/)

## Strict Boundaries

### What CLI owns
- Command definitions and argument parsing (`main.py`)
- Local service lifecycle orchestration (`local_supervisor.py`)
- Configuration skeleton generation (`commands/config.py`)
- User-facing output formatting (Rich console)

### What CLI does NOT own
- **Storage logic** — delegates to `contextunity.brain.storage.portable` and `contextunity.brain.storage.sqlite`
- **Service implementation** — calls factory functions (`create_local_brain()`, `create_local_router()`, `create_local_worker()`)
- **Business logic** — zero domain logic lives here
- **Configuration parsing** — delegates to `contextunity.core.config`

### Import rules
```python
# ✅ Correct: lazy imports inside command functions
@app.command()
def brain_export():
    from contextunity.brain.storage.portable import BrainPortableArchiveWriter

# ❌ Wrong: top-level imports of heavy dependencies
from contextunity.brain.storage.portable import BrainPortableArchiveWriter  # at module level
```

All heavy imports (`brain`, `router`, `worker`, `view`) MUST be lazy (inside functions). Only `typer`, `rich`, and `contextunity.core` are imported at module level.

## Module Map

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

## Service Factory Paths

| Service | Import path | Function |
|---------|-------------|----------|
| Brain | `contextunity.brain.service.local` | `create_local_brain()` |
| Router | `contextunity.router.service.local` | `create_local_router()` |
| Worker | `contextunity.worker.local` | `create_local_worker()` |

All three factories follow the same naming pattern: `<package>.local` with a `create_local_<service>()` function.

## Command Architecture

### Execution flow for `contextunity up`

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
  4. subprocess: Django View on :8300 (CU_LOCAL_MODE=1)
  5. await SIGINT/SIGTERM → graceful shutdown
```

### Execution flow for `contextunity local brain-export`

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

### Execution flow for `contextunity local brain-validate`

```
User runs: contextunity local brain-validate ./brain-export-v1
  ↓
BrainPortableArchiveReader(archive_path).validate()
  ↓ errors?
  ├── errors → prints list, exit(1)
  └── clean  → prints manifest summary
```

## Key Dependencies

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

## Agent Rules

1. **No business logic in CLI** — commands are thin wrappers that call platform APIs.
2. **Lazy imports** — heavy dependencies inside functions, not at module level. `main.py` must stay importable without Brain/Router/Worker installed.
3. **No direct database access** — use `SqliteVecStorageBackend` or `BrainPortableArchiveWriter`, never raw SQL.
4. **No `os.getenv()` for managed settings** — use `contextunity.core.config.get_env()`.
5. **Error handling** — catch `ConfigurationError` explicitly; show user-friendly Rich messages, then `raise typer.Exit(1)`.
6. **No commit/push without approval** — per global AGENTS.md rules.
7. **400-line limit** — `main.py` must stay under 400 lines. If it grows, extract new subcommands into `commands/`.
8. **Test with** `uv run contextunity --help` and `uv run python -c "from contextunity.cli.main import app"` for import smoke.
9. **Target resolution is fail-closed** — unknown targets (including `stack:*`) must fail with an error, not silently fall back to local mode.
10. **Blueprint config key wins** — use `cli.default_target` in `contextunity.yml`, not `cli.default_up_target`.
