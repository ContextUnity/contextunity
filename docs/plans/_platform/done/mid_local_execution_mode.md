# ContextUnity Local Execution Mode

> **Status**: Partially implemented
> **CLI entry point**: `contextunity up` / `contextunity local up`
> **Last updated**: 2026-05-07

This document describes the architecture for zero-dependency local development mode, bypassing heavy infrastructure (Temporal, PostgreSQL, Redis).

## 1. Goal

Provide a frictionless, offline-capable developer experience identical to production in behavior, powered by embedded Python engines: **SQLite + sqlite-vec** for Brain (vectors + metadata) and **Huey** for Worker (queues + scheduling).

## 2. Current Architecture

### 2.1 CLI Entry Points

| Command | Description | Status |
|---------|-------------|--------|
| `contextunity up` | Start platform (resolves target from `cli.yaml`) | ✅ Implemented |
| `contextunity local up` | Start fully local, gracefully degraded platform | ✅ Implemented |
| `contextunity local brain-export` | Export local Brain data to portable JSONL archive | ✅ Implemented |
| `contextunity local brain-validate` | Validate portable archive before import | ✅ Implemented |
| `contextunity local create-view-admin` | Create Django superuser for View admin | ✅ Implemented |
| `contextunity status` | Check running services (Redis discovery) | ✅ Implemented |
| `contextunity config show` | Display resolved configuration | ✅ Implemented |
| `contextunity version` | Show CLI version | ✅ Implemented |

### 2.2 LocalSupervisor (`local_supervisor.py`)

Manages lifecycle of gracefully degraded local services:

1. **Sets environment** — `CU_LOCAL_MODE=1`
2. **Starts gRPC servers** — Brain (50051), Router (50052), Worker (50053) via async factories
3. **Spawns View** — Django dev server on port 8300 (subprocess with auto-migrate)
4. **Graceful shutdown** — SIGINT/SIGTERM handler, process termination with grace period

### 2.3 ContextBrain: Local Vector Storage (SQLite + sqlite-vec)

In local mode, Brain uses `SqliteVecStorageBackend` — file-backed storage at `~/.contextunity/brain_local.sqlite3`.

**Storage modules** (all under `services/brain/src/contextunity/brain/storage/sqlite/`):

| Module | Responsibility |
|--------|---------------|
| `connection.py` | Connection management, WAL mode |
| `schema.py` | DDL with `IF NOT EXISTS` auto-bootstrap |
| `store.py` | Unified `SqliteVecStorageBackend` facade |
| `episodes.py` | Episodic memory CRUD |
| `facts.py` | Knowledge items / facts |
| `search.py` | Vector similarity search via sqlite-vec |
| `graph.py` | Knowledge graph operations |
| `taxonomy.py` | Taxonomy/category storage |
| `blackboard.py` | Shared workspace for agent collaboration |
| `traces.py` | Operation tracing |
| `codecs.py` | Serialization/deserialization helpers |

**Portable export** — `BrainPortableArchiveWriter` produces validated JSONL archives importable into the full Postgres platform via CLI (`contextunity local brain-export`).

### 2.4 ContextWorker: Local Task Engine (Huey)

Temporal is substituted with **Huey** (`SqliteHuey` for local, `RedisHuey` for production-adjacent):

- **Local mode**: `SqliteHuey(filename='.contextunity/worker_local.db')` — no Redis required
- **Engine abstraction**: `BaseTaskEngine` → `HueyEngine` / `TemporalEngine` — selected by `WORKER_ENGINE` env var
- **Config**: `worker_engine: "huey"` in `WorkerConfig`
- **Current state**: HueyEngine is a functional stub — enqueues and logs workflows, returns simulated completion

### 2.5 ContextRouter: Seamless Compatibility

LangGraph-powered Router runs entirely in-memory, dynamically connects to Local Worker and Local Brain over gRPC. No internal refactoring required — environment propagation only.

## 3. Environment Variables

```python
os.environ["CU_LOCAL_MODE"] = "1"
os.environ["WORKER_ENGINE"] = "huey"
os.environ["CU_BRAIN_MODE"] = "local"
os.environ["EMBEDDER_TYPE"] = "local"  # SentenceTransformers
```

## 4. Exception Handling

| Exception | Location | Purpose |
|-----------|----------|---------|
| `ServiceStartupError` | `contextunity.core.exceptions` | gRPC factory or subprocess startup failure |
| `ConfigurationError` | `contextunity.core.exceptions` | Missing config / manifest |
| `RedisNotAvailable` | `contextunity.core.exceptions` | Redis optional dependency missing (graceful degradation) |

## 5. Outstanding Work

### 5.1 Open Items

- [ ] `LocalSupervisor` catches bare `ImportError`/`Exception` — should use `ServiceStartupError`
- [ ] HueyEngine `start_workflow` is a stub — needs real task execution for local workflows
- [ ] DuckDB backend (`duckdb_store.py`) exists but local factory uses MagicMock for it — decide deprecate or integrate
- [ ] Missing `contextunity stop` command — currently only Ctrl+C shutdown
- [ ] No health checks in local mode — `contextunity status` requires Redis
- [x] **TUI Mode** — See [`high_tui_observability.md`](high_tui_observability.md) for full plan

### 5.2 Completed (2026-05-07)

- [x] Discovery module refactored: `discovery.py` (847 lines) → `discovery/` subpackage (7 modules, all under 400-line limit)
- [x] `RedisNotAvailable` → canonical `ConfigurationError` subclass in `exceptions.py`
- [x] `ServiceStartupError` exception added for local bootstrap failures
- [x] `exceptions.py` split: gRPC handlers extracted to `grpc_errors.py` (separate concern)
- [x] TypedDict schemas (`ProjectRecord`, `ProjectKeyInfo`) for Redis registry entries
- [x] Bootstrap `api.py` — early `ProjectSection.model_validate()` for typed identity extraction
- [x] Type annotations hardened across exceptions, discovery, bootstrap modules

### 5.3 Completed (2026-05-08)

- [x] **Config Isolation (v2)**: Core's `_read_service_file` is the SSOT factory used by both services and CLI. `contextunity.yml` no longer exists in core — it's just another `service_name` for the CLI. Services and CLI differ only in `fallback_dirs` passed to the factory.
- [x] **Config Precedence**: `ENV vars > .env (CWD) > config file (YAML/TOML) > class defaults`. Config file resolution: `CU_{SERVICE}_CONFIG_FILE → CU_CONFIG_DIR → fallback_dirs → /etc/contextunity/`. Services default fallback to `[CWD]`, CLI to `[CWD/.contextunity, ~/.contextunity]`.
- [x] **CU_CONFIG_DIR**: Shared by CLI and services. Overrides fallback_dirs when set. `.env` always loaded from CWD regardless.
- [x] **PlatformConfig → CliConfig**: Moved `PlatformConfig` from `core.config.models` to `cli.config.CliConfig`. `get_core_config()` now returns pure `SharedConfig` (service_name="core"), immune to CLI config poisoning.
- [x] **View SQLite Compatibility**: All `brain_db/` query modules (traces, analytics, episodes, knowledge, agents) rewritten as dual-dialect (PostgreSQL + SQLite). PG-only constructs (`jsonb_build_object`, `::int`, `PERCENTILE_CONT`, `MODE() WITHIN GROUP`, `interval`, `date_trunc`, `LEFT()`) replaced with SQLite equivalents when running locally.
- [x] **View ↔ Brain DB Link**: Django settings now configure a `'brain'` database alias pointing to `brain_local.sqlite3` in local mode (and `brain` schema in PG mode), so View reads actual Brain data instead of its own empty DB.
- [x] **CLI Config → Services**: CLI passes config location via `CU_CONFIG_DIR`. Service modules load config via core `load_service_config()` with `fallback_dirs`.
- [x] **RedisConfig Elimination**: Removed legacy Router-specific `RedisConfig` (host/port/db/password decomposition). All Redis access now uses `SharedConfig.redis.url` + `SharedConfig.redis.enabled` as single source of truth. Affected modules: `persistence.py`, `cache.py`, `redis_saver.py`, `redis_memory.py`, `dispatcher.py`. `RedisProvider.from_url()` classmethod added for URL-based initialization.
- [x] **Config Test Fix**: Default SharedConfig tests updated — `local_mode=True` preserves explicit shield/zero URLs; `redis.enabled=False` clears `redis.url`. (See `test_local_mode_preserves_config` and `test_redis_disabled_clears_url`.)
