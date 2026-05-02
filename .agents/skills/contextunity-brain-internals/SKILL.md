---
name: contextunity-brain-internals
description: Manage ContextBrain knowledge store, vectors, graph, and gRPC service.
---

# Brain Operations Skill

Use this skill to inspect, debug, and manage ContextBrain.

## Architecture

Brain uses a **modular mixin-based** storage pattern and handler-based gRPC service:

```
services/cu/brain/src/cu/brain/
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

## Running Brain

```bash
# Start service
cd services/brain
uv run python -m contextbrain

# Run tests
uv run --package contextbrain pytest

# Init/migrate database
uv run alembic upgrade head
```

## Common SQL Queries

### Check knowledge store
```sql
SELECT count(*) FROM knowledge_nodes;
SELECT source_type, count(*) FROM knowledge_nodes GROUP BY source_type;
```

### Inspect graph edges
```sql
SELECT relation_type, count(*) FROM knowledge_edges GROUP BY relation_type;
```

### Check vector index status
```sql
SELECT * FROM pg_stat_user_indexes WHERE relname LIKE '%embedding%';
```

### Taxonomy inspection
```sql
SELECT domain, count(*) FROM taxonomy_nodes GROUP BY domain;
```

### News posts
```sql
SELECT count(*) FROM news_posts;
SELECT status, count(*) FROM news_posts GROUP BY status;
```

## Proto Reference

All Brain RPCs defined in `services/cu/core/protos/brain.proto`.
Key methods: Search, Upsert, GraphSearch, GetTaxonomy, SyncTaxonomy, AddEpisode, GetRecentEpisodes, UpsertFact, LogTrace, GetTraces.

## Key Config

```bash
BRAIN_DATABASE_URL="postgres://user:pass@localhost:5432/brain"
BRAIN_GRPC_PORT=50051
BRAIN_EMBEDDER="vertex-ai"
BRAIN_VECTOR_DIMENSION=768
```

## Constraints & Architecture Laws

- **Multi-Tenant Isolation**: Data must be strictly partitioned by `tenant_id`. No cross-tenant bleeding.
- **Vector Dimensions**: `PGVECTOR_DIM` MUST match embedder model (1536 for OpenAI, 768 for local).
- **Latency**: Vector retrieval must stay < 1s, Reranking < 500ms.
- **Persistence**: All writes must be idempotent.
- **Modular Schema Architecture**: Use `build_schema_sql(vector_dim=1536, include_commerce=True, include_news_engine=True)` depending on project needs.
- **No Local DBs**: Projects should NEVER have their own knowledge databases. They must stream updates to Brain via SDK.

## Gaining Capabilities (Adding New Methods)
When extending Brain's gRPC capabilities, follow this golden path:
1. Add the method to `brain.proto`: `rpc NewMethod(ContextUnit) returns (ContextUnit);`
2. Run `uv run python scripts/build_protos.py`.
3. Create the strictly-typed Pydantic payload models in `payloads.py`.
4. Implement the logic in `service/handlers/`, properly validating the generic `ContextUnit` wrapping.
5. Add the user-facing SDK proxy method to `ContextCore`'s `BrainClient`.
