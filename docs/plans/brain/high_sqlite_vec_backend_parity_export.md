# SQLite-Vec Brain Backend Parity & Export
**Initiative**: `services/brain` local storage backend
**Priority**: High
**Status**: ✅ Implemented

## 1. Context & Goal
ContextUnity needs a local Brain backend backed by SQLite/`sqlite-vec` so `contextunity local up` can run without Postgres. The local backend must be useful for operator/developer workflows, but it must not become a privileged platform bypass or a second divergent Brain implementation.

Current local work introduced `services/brain/src/contextunity/brain/storage/sqlite_vec_store.py`, but it is already a 690-line monolith and is drifting toward a hand-copied Postgres implementation. The production Postgres backend is modular (`base.py`, `blackboard.py`, `traces.py`, `taxonomy.py`, `graph.py`, `search.py`, `episodes.py`, `helpers.py`), while SQLite currently combines schema, serialization, graph, vector search, blackboard, traces, taxonomy, episodes, and facts in one file.

**Critical discovered bug**: Brain handlers do **not** call the legacy SQLite methods `blackboard_write(tenant, key, value, user_id)` / `blackboard_read(tenant, key)`. `services/brain/src/contextunity/brain/service/handlers/blackboard.py` calls `self.storage.write_blackboard(tenant_id=..., scope_path=..., content=..., metadata=..., ttl_seconds=..., created_by=...)` and `self.storage.read_blackboard(ids=..., tenant_id=...)`. Therefore a key-value blackboard is not contract-compatible. Local Brain blackboard must implement the Postgres-shaped UUID record API with `scope_path`, `ttl_seconds`, `created_by`, JSON `content`, JSON `metadata`, and tenant-filtered batched reads.

**Goal**: make SQLite/`sqlite-vec` a contract-compatible local Brain backend with portable export/import into full Postgres platform setup.

**Rationale & Impact (MANDATORY)**:
- **Developer experience**: `contextunity local up` should work on a laptop without Docker/Postgres for basic Brain, Router, Worker, and View flows.
- **No throwaway data**: local experimentation must be exportable into the full platform instead of being trapped in `~/.contextunity/*.sqlite3`.
- **No backend drift**: Brain service handlers should depend on a shared storage contract, not on Postgres-specific or SQLite-specific accidental methods.
- **Security posture**: local mode may degrade infrastructure, but it must preserve tenant scoping, token/interceptor seams, provenance, and explicit unsupported-mode errors.
- **Maintainability**: no file in the new SQLite backend may exceed the 400-line rule; logic must be split by domain like Postgres.

## 2. Boundaries & Invariants

### Affected files/directories
- `services/brain/src/contextunity/brain/storage/sqlite_vec_store.py` — **deleted** (monolith removed, no compatibility wrapper).
- `services/brain/src/contextunity/brain/storage/sqlite/` — modular SQLite backend (12 domain modules).
- `services/brain/src/contextunity/brain/storage/contracts.py` — canonical `KnowledgeStoreProtocol` (17 methods).
- `services/brain/src/contextunity/brain/storage/portable/` — archive package (models, writer, reader, importer).
- `services/brain/src/contextunity/brain/storage/postgres/store/*.py` — adapted where needed for shared protocol.
- `services/brain/src/contextunity/brain/service/local.py` — wired to modular SQLite backend.
- `services/brain/tests/unit/test_storage_contract.py` — contract compliance tests.
- `services/brain/tests/unit/test_storage_parity.py` — shared parity tests.
- `services/brain/tests/unit/test_portable_archive.py` — archive export/import/idempotency tests.
- `packages/cli/src/contextunity/cli/main.py` — `brain-export` and `brain-validate` CLI commands.

### Hard invariants
- **No direct production `pb2.ContextUnit` construction in storage logic.** gRPC handlers and SDK must use Pydantic `ContextUnit`/payload models with provenance.
- **No RLS bypass in production path.** Postgres import must go through `PostgresKnowledgeStore` methods, not raw SQL inserts into production tables.
- **No privileged CLI shortcut.** Export/import commands must call official Brain SDK/gRPC or explicit Brain service methods; CLI must not open Postgres directly.
- **No tenantless writes.** Every stored/exported record must carry `tenant_id`; user-scoped data must carry `user_id` or explicit `null` if service-scoped.
- **No project/business defaults.** Platform code must not bake in Traverse/commerce/customer IDs. Use `default` only for local developer bootstrap if explicitly documented.
- **No silent degradation.** Unsupported local operations must return typed `UnsupportedLocalModeError`/`ConfigurationError`-style errors, not empty success.
- **No 400+ line files.** Split any new or existing touched module before completion.
- **No raw DB dump as canonical migration.** SQLite file copy is allowed only as debug backup; platform migration uses portable archive v1.

## 3. Target Architecture (Implemented)

```text
services/brain/src/contextunity/brain/storage/
  contracts.py          # KnowledgeStoreProtocol (17 methods)
  portable/             # Portable Archive v1 package
    __init__.py          # public API re-exports
    models.py            # Pydantic records (extra='forbid')
    writer.py            # BrainPortableArchiveWriter
    reader.py            # BrainPortableArchiveReader + validation
    importer.py          # import_portable_archive (idempotent)
  sqlite/
    __init__.py
    store.py             # composed facade implementing KnowledgeStoreProtocol
    connection.py        # connection lifecycle helpers
    schema.py            # DDL + schema_version management only
    codecs.py            # JSON/vector serialization helpers
    blackboard.py        # write/read/prune blackboard (UUID record API)
    traces.py            # log_trace/get_traces
    taxonomy.py          # upsert_taxonomy/get_all_taxonomy
    graph.py             # upsert_graph/graph_search
    search.py            # hybrid_search vector/text approximation
    episodes.py          # add/get/count/delete episodes
    facts.py             # upsert_fact/get_user_facts
```

`sqlite_vec_store.py` — **deleted**. All imports migrated to `from contextunity.brain.storage.sqlite import SqliteVecStorageBackend`. No backward-compatibility wrapper; this is a new contract.

## 4. Storage Contract

Create `KnowledgeStoreProtocol` in `storage/contracts.py`. Start with methods actually used by Brain handlers, not every internal Postgres helper.

Minimum required contract:

```python
from typing import Any, Protocol

class KnowledgeStoreProtocol(Protocol):
    async def ensure_schema(self, include_commerce: bool = False, vector_dim: int = 1536) -> None: ...

    async def write_blackboard(
        self,
        *,
        tenant_id: str,
        scope_path: str,
        content: dict[str, Any],
        metadata: dict[str, Any] | None = None,
        ttl_seconds: int | None = None,
        created_by: str | None = None,
    ) -> dict[str, Any]: ...
    async def read_blackboard(self, *, ids: list[str], tenant_id: str) -> list[dict[str, Any]]: ...
    async def prune_expired_blackboard(self, *, tenant_id: str | None = None) -> int: ...

    async def log_trace(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_traces(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]: ...

    async def upsert_taxonomy(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_all_taxonomy(self, *, tenant_id: str, domain: str | None = None) -> list[dict[str, Any]]: ...

    async def upsert_graph(self, nodes: list[Any], edges: list[Any], *, tenant_id: str, user_id: str | None = None) -> Any: ...
    async def graph_search(self, *args: Any, **kwargs: Any) -> list[Any]: ...
    async def hybrid_search(self, *args: Any, **kwargs: Any) -> list[Any]: ...

    async def add_episode(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_recent_episodes(self, *args: Any, **kwargs: Any) -> list[Any]: ...
    async def count_episodes(self, *args: Any, **kwargs: Any) -> int: ...
    async def get_old_episodes(self, *args: Any, **kwargs: Any) -> list[Any]: ...
    async def delete_old_episodes(self, *args: Any, **kwargs: Any) -> int: ...

    async def upsert_fact(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_user_facts(self, *args: Any, **kwargs: Any) -> list[Any]: ...
```

Then tighten `Any` to existing domain models as each parity test lands. Do not invent a huge abstract base class first.

## 5. Portable Archive v1 (Implemented)

Canonical archive format in `storage/portable/` package. Import path:
```python
from contextunity.brain.storage.portable import (
    BrainPortableArchiveWriter,
    BrainPortableArchiveReader,
    import_portable_archive,
)
```

Directory format:

```text
brain-export-v1/
  manifest.json
  records.jsonl
  embeddings.jsonl
```

`manifest.json` required fields:

```json
{
  "format": "contextunity.brain.portable.v1",
  "source_backend": "sqlite-vec",
  "schema_version": 1,
  "vector_dim": 1536,
  "created_at": "2026-05-07T00:00:00Z",
  "record_counts": {},
  "tenants": ["default"]
}
```

`records.jsonl` record types:

```json
{"type":"blackboard","tenant_id":"...","id":"uuid","scope_path":"graph.step1","content":{},"metadata":{},"created_by":"agent-x","created_at":"...","ttl_until":null}
{"type":"trace","tenant_id":"...","trace_id":"uuid","agent_id":"gardener","session_id":null,"graph_name":"...","tool_calls":[],"token_usage":{},"timing_ms":null,"metadata":{},"created_at":"..."}
{"type":"taxonomy","tenant_id":"...","domain":"product","name":"Gear","path":"product.gear","keywords":["outdoor"],"metadata":{}}
{"type":"knowledge_node","tenant_id":"...","id":"...","content":"...","node_kind":"concept","metadata":{},"embedding_ref":"emb:node:abc123"}
{"type":"knowledge_edge","tenant_id":"...","source_id":"...","target_id":"...","relation":"...","weight":1.0,"metadata":{}}
{"type":"episode","tenant_id":"...","user_id":"...","episode_id":"...","content":"...","session_id":null,"metadata":{},"created_at":"...","embedding_ref":"emb:episode:xyz"}
{"type":"fact","tenant_id":"...","user_id":"...","fact_key":"favorite_color","fact_value":"blue","confidence":1.0,"source_id":null}
```

Rules (all enforced):
- Every line validates with Pydantic `ConfigDict(extra="forbid")`.
- Export is explicit tenant selection only.
- Import is idempotent: `INSERT OR REPLACE` for blackboard, traces, episodes; `ON CONFLICT DO UPDATE` for facts, taxonomy, graph nodes/edges.
- Import raises `StorageError` on any failure — no silent degradation.
- Embeddings are exported, validated (dim check), and imported for both episodes and graph nodes.
- Archive dimension validated against manifest before import.

## 6. Execution Steps (Completed)

### Phase 0 — Safety baseline ✅
- [x] Verified handler method names match Postgres contract.
- [x] Import smoke tests pass for `local.py`, `worker.local`.
- [x] Handler/storage usage scan completed — 17 required methods identified.

### Phase 1 — Define contract ✅
- [x] Created `contracts.py` with `KnowledgeStoreProtocol` (17 methods).
- [x] `test_storage_contract.py` — 45 tests verifying both backends expose required methods.

### Phase 2 — Split SQLite monolith ✅
- [x] Created `sqlite/` package with 12 modules: `store.py`, `connection.py`, `schema.py`, `codecs.py`, `blackboard.py`, `traces.py`, `taxonomy.py`, `graph.py`, `search.py`, `episodes.py`, `facts.py`.
- [x] `sqlite_vec_store.py` deleted — no backward-compatibility wrapper. Zero references remain.
- [x] All files under 400 lines (max: 250).
- [x] Canonical import: `from contextunity.brain.storage.sqlite import SqliteVecStorageBackend`.

### Phase 3 — Local parity behavior ✅
- [x] Blackboard parity: UUID record API, `scope_path`, `ttl_seconds`, `created_by`, tenant filtering, TTL exclusion.
- [x] Traces parity: tenant/session/agent filters.
- [x] Taxonomy parity: domain filtering, stable paths.
- [x] Graph parity: upsert nodes/edges, `graph_search(max_hops=N)` with iterative BFS.
- [x] Search parity: `sqlite-vec` vector search + FTS text fallback.
- [x] Episodes/facts parity: add/get/count/delete episodes, upsert/get facts.
- [x] `test_storage_parity.py` — 27 parity tests.

### Phase 4 — Export/import implementation ✅
- [x] Created `storage/portable/` package:
  - `models.py` — 7 record models + `PortableManifest` + `EmbeddingRecord` (all `extra="forbid"`).
  - `writer.py` — `BrainPortableArchiveWriter` with direct SQL export for all record types + embeddings.
  - `reader.py` — `BrainPortableArchiveReader` with validation, embedding ref consistency, dim checks.
  - `importer.py` — `import_portable_archive()` with:
    - Idempotent import for all record types (`INSERT OR REPLACE` for SQLite).
    - Embedding restore for episodes and graph nodes.
    - `tenant_map` remapping.
    - `dry_run=True` default (safe by default).
    - `StorageError` on any failure — no silent degradation.
- [x] `test_portable_archive.py` — 24 tests including idempotency for blackboard, traces, episodes.

### Phase 5 — Service and CLI integration ✅
- [x] `local.py` wired to `SqliteVecStorageBackend` from `storage.sqlite`.
- [x] CLI commands: `contextunity local brain-export`, `contextunity local brain-validate`.
- [x] CLI imports from `contextunity.brain.storage.portable`.

### Phase 6 — Verification gate ✅
- [x] 96/96 tests pass (45 contract + 27 parity + 24 archive).
- [x] 0 ruff errors.
- [x] All files under 300 lines.
- [x] Import smoke: `sqlite`, `portable`, `local`, `cli` — all OK.

## 7. Acceptance Criteria
- [x] `sqlite_vec_store.py` deleted — replaced by `storage/sqlite/` package (12 modules, max 250 lines).
- [x] SQLite and Postgres backends satisfy `KnowledgeStoreProtocol` (17 methods, 45 contract tests).
- [x] Local Brain supports all 7 domains at contract level: blackboard, traces, taxonomy, graph, search, episodes, facts.
- [x] Blackboard passes handler-shaped tests: `write_blackboard` → `read_blackboard`, tenant mismatch returns empty, TTL exclusion/prune works.
- [x] `max_hops` in local graph search is not silently ignored (iterative BFS).
- [x] Portable archive v1 exports all record types including embeddings, dry-run validates before import.
- [x] Import is fully idempotent — double-import produces no duplicates (tested for blackboard, traces, episodes).
- [x] Import raises `StorageError` on any error — no silent partial success.
- [x] Postgres import path uses official store methods, not raw SQL.
- [x] 96/96 tests pass, 0 ruff errors.

## 8. Design Decisions
> [!NOTE]
> This plan intentionally avoids making SQLite a perfect production Postgres clone. The target is **contract-level local compatibility plus portable export/import**, not database-level feature parity.

Key decisions made during implementation:
1. `storage/contracts.py` + `storage/sqlite/` package — approved.
2. `sqlite_vec_store.py` deleted without backward-compat wrapper — no consumers remained.
3. `storage/portable/` package (not flat files) — clean separation of writer/reader/importer.
4. Import uses `INSERT OR REPLACE` directly for SQLite (bypasses store API for idempotency); Postgres fallback uses official store methods.
5. Episode export uses direct SQL query, not `get_old_episodes()` — the latter's `<` timestamp comparison loses records created at the current second.
