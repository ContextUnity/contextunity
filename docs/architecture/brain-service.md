# Brain Service Architecture

ContextBrain is the centralized knowledge, vector, and graph storage service in the ContextUnity ecosystem.

**Local / production storage:** public Brain APIs (cells, blackboard, synapses, episodes, embedding RPCs) are the same on SQLite and Postgres; only the storage backend changes. See [local-prod-parity.md](local-prod-parity.md).

## Directory Layout

```
services/brain/src/contextunity/brain/
├── service/
│   ├── server.py              # gRPC server with interceptor stack
│   ├── brain_service.py       # Main BrainService (mixin composition)
│   ├── interceptors.py        # BrainPermissionInterceptor
│   ├── helpers.py             # Token/tenant validation
│   ├── payloads.py            # Pydantic validation for gRPC
│   └── handlers/              # Domain-specific handlers
│       ├── knowledge.py       # Search, upsert, graph
│       ├── memory.py          # Episodic/entity memory
│       ├── traces.py          # Agent execution traces
│       ├── taxonomy.py        # Taxonomy CRUD
│       ├── commerce.py        # Commerce/verification
│       └── news.py            # News engine
├── storage/postgres/
│   ├── store/                 # Mixin pattern
│   │   ├── base.py            # Connection management
│   │   ├── search.py          # Vector search (pgvector)
│   │   ├── graph.py           # Knowledge graph CRUD
│   │   ├── episodes.py        # Memory
│   │   └── taxonomy.py        # Categories (ltree)
│   ├── news.py                # News post storage
│   └── schema.py              # DDL definitions
└── core/
    ├── config/                # BrainConfig
    ├── tokens.py              # AccessManager
    └── exceptions.py          # ContextbrainError (thin wrapper → contextcore.exceptions)
```

## Architectural Invariants

* **Multi-Tenant Isolation**: All stored data must be strictly partitioned by `tenant_id`. Cross-tenant reading or writing is strictly forbidden.
* **Vector Dimensions**: `PGVECTOR_DIM` must match the configured embedder model (1536 for OpenAI, 768 for local embedders/Vertex AI).
* **Latency Limits**: Vector retrieval must execute in under 1 second, and reranking must complete in under 500ms.
* **Persistence & Idempotency**: BrainCells are idempotent within their producer. A producer-neutral exact-content fingerprint supports duplicate detection, but cross-source evidence is not merged into mutable metadata; first-class provenance belongs to Engram consolidation.
* **Modular Schema**: The database schema is initialized dynamically via `build_schema_sql(vector_dim=X, include_commerce=True, include_news_engine=True)` depending on the active platform modules.
* **Centralization**: Domain projects must never deploy standalone databases for knowledge storage; they must consume and stream updates to ContextBrain using the `BrainClient` SDK.

## gRPC API Surface

All ContextBrain endpoints are defined in `packages/core/protos/brain.proto`. Key endpoints include:
* `Search` / `Upsert` / `GraphSearch` — knowledge storage & retrieval
* `GetTaxonomy` / `SyncTaxonomy` — hierarchical category management (using PostgreSQL `ltree`)
* `AddEpisode` / `GetRecentEpisodes` — episodic memory storing agent contexts
* `LogTrace` / `GetTraces` — observability tracing for reasoning chains
* `GetEmbeddingCapability` — tenant-scoped gate/vector-backend readiness for Worker preflight; it never loads or calls the embedding provider

---

## Database Architecture & Migrations

ContextBrain uses PostgreSQL (with `pgvector` and `ltree` extensions) as its primary storage engine, supplemented by DuckDB/Cognee for local/ephemeral analytical graph processing.

### Database Store Mixins
The database class in `storage/postgres/store/base.py` is composed of discrete mixins to partition database code cleanly:
* `SearchMixin`: Vector-based search operations utilizing `pgvector` functions.
* `GraphMixin`: Nodes, edges, and semantic triples management.
* `EpisodesMixin`: Episodic memory recording for agent runs.
* `TaxonomyMixin`: Category hierarchy lookups using Postgres `ltree`.

### Schema & Migrations Golden Path
ContextBrain uses Alembic for schema migrations. Do not run ad-hoc raw SQL commands to modify tables.
1. **Schema DDL Definition**: Define new models or update schemas in `storage/postgres/schema.py` using SQLAlchemy.
2. **Generate Migration**: Run alembic auto-generation command:
   ```bash
   uv run alembic -c services/brain/alembic.ini revision --autogenerate -m "description"
   ```
3. **Inspect Migration**: Open the generated migration script in `services/brain/migrations/versions/` to verify correctness.
4. **Apply Migration**: Run database upgrade command to update the schema:
   ```bash
   uv run alembic -c services/brain/alembic.ini upgrade head
   ```

### Hybrid Engine (DuckDB & Cognee)
For fast local experimentation and memory consolidation workflows:
* **DuckDB Store**: An embedded SQL store (`storage/duckdb_store.py`) used for temporary session-scoped analysis and memory pruning tests.
* **Cognee**: An automatic pipeline engine that parses input chunks, computes vector embeddings, and constructs memory graphs within DuckDB or Postgres.

---

## gRPC RPC Handler Mapping

The gRPC server routes incoming requests in `service/server.py` to corresponding domain handlers under `service/handlers/`.

| gRPC Method | Handler File | Storage Mixin / Function |
|-------------|--------------|-------------------------|
| `Search` | `handlers/knowledge.py` | `SearchMixin.search_vectors()` |
| `Upsert` | `handlers/knowledge.py` | `SearchMixin.upsert_vector()` |
| `GraphSearch`| `handlers/knowledge.py` | `GraphMixin.query_triples()` |
| `SyncTaxonomy`| `handlers/taxonomy.py` | `TaxonomyMixin.sync_ltree()` |
| `GetTaxonomy`| `handlers/taxonomy.py` | `TaxonomyMixin.get_ltree()` |
| `AddEpisode` | `handlers/memory.py` | `EpisodesMixin.insert_episode()` |
| `GetRecentEpisodes`| `handlers/memory.py` | `EpisodesMixin.fetch_episodes()` |
| `LogTrace` | `handlers/traces.py` | `schema.py:TraceTable` (direct SQLAlchemy) |

---

## Security & Authorization Interceptor Stack

All client calls to ContextBrain are intercepted by `BrainPermissionInterceptor` in `service/interceptors.py` before executing the target handler.

### Interceptor Flow
1. **Token Retrieval**: Extract `authorization` metadata header containing the base64-encoded `ContextToken`.
2. **Signature Verification**: Validate token signature using public keys fetched from Shield or key config.
3. **Tenant & Scope Boundary**: For the target RPC method, verify that the token scopes possess the required permission matching the project/tenant context:

| RPC Method | Required Permission Scope |
|------------|---------------------------|
| `Search`, `GraphSearch`, `GetTaxonomy`, `GetRecentEpisodes`, `GetTraces` | `brain:read` |
| `Upsert`, `SyncTaxonomy`, `AddEpisode`, `LogTrace` | `brain:write` |
| `CommerceVerification` | `brain:commerce` |

4. **Context Injection**: Set `context.user_id` and `context.tenant_id` on the gRPC connection context based on variables extracted from the token. Handlers must strictly read these values to isolate database operations.

---

## Configuration Settings

ContextBrain is configured using the following environment variables (mapped to the `BrainConfig` Pydantic schema):

| Environment Variable | Default Value | Description |
|----------------------|---------------|-------------|
| `BRAIN_PORT` | `50051` | Port for the gRPC service daemon. |
| `POSTGRES_URL` | `postgresql://postgres:postgres@localhost:5432/contextbrain` | Primary PostgreSQL database connection string. |
| `PGVECTOR_DIM` | `768` | Deployment-wide embedding dimension; must equal the configured provider dimension (default ONNX=768, OpenAI commonly 1536). |
| `REDIS_URL` | `redis://localhost:6379/1` | Brain cache for tokens and configuration. |
| `ENABLE_COGNEE` | `false` | Enable/disable the Cognee memory pipeline. |
| `ENABLE_DUCKDB_FALLBACK` | `true` | Enable/disable DuckDB local storage fallbacks. |

The default production Brain image installs only the ONNX embedding extra and
contains the pinned EmbeddingGemma graph, external weights, and tokenizer. It
resolves that cache with Hugging Face offline mode at runtime. Base Python and
CLI installations remain light; local vector use requires the documented ONNX
and `sqlite-vec` extras.

---

## Golden Path: Adding a New gRPC Method

When extending ContextBrain capabilities, follow this implementation flow:
1. **Proto Definition**: Add the RPC signature in `packages/core/protos/brain.proto`:
   ```proto
   rpc NewMethod(ContextUnit) returns (ContextUnit);
   ```
2. **Rebuild Protos**: Run the compiler script to regenerate Python stubs:
   ```bash
   uv run python scripts/build_protos.py
   ```
3. **Pydantic Payloads**: Define strictly-typed input/output payload models in `service/payloads.py` to validate payload data.
4. **Implement Handler**: Create or update a handler under `service/handlers/`, ensuring it validates the token context and tenant boundaries.
5. **Update Service Mixin**: Expose the method inside `brain_service.py` by routing the gRPC call to the new handler.
6. **SDK Client**: Expose a user-friendly wrapper method in the `BrainClient` class under `packages/core/src/contextunity/core/sdk/brain.py`.
