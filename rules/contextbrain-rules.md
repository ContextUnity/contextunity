---
trigger: always_on
---

# ContextBrain Rules (Smart Memory)

## Role
ContextBrain is the intelligence hub. It manages long-term memory, knowledge retrieval (RAG), and the Knowledge Graph.

## Core Responsibilities
1. **RAG Engine**: Ownership of the Retrieval-Augmented Generation pipeline.
   - **Pipeline**: Initial search -> Rerank -> Context Assembly.
2. **Knowledge Store**: Management of PostgreSQL + pgvector.
3. **Knowledge Graph**: Maintenance of entity-relationship graphs.
4. **Ingestion Pipelines**: ETL processes for transforming raw data into indexed knowledge.

## Modular Schema Architecture

Brain uses a modular schema system. Only install what you need:

```python
from contextunity.brain.storage.postgres.schema import build_schema_sql

# Core only (knowledge nodes, edges, episodes, user_facts)
statements = build_schema_sql(vector_dim=1536)

# Core + Commerce (for Traverse e-commerce)
statements = build_schema_sql(vector_dim=1536, include_commerce=True)

# Core + NewsEngine (for PinkPony news pipeline)
statements = build_schema_sql(vector_dim=1536, include_news_engine=True)
```

### Module Contents

| Module | Tables | Use Case |
|--------|--------|----------|
| **core** | knowledge_nodes, knowledge_edges, knowledge_aliases, episodic_events, user_facts | Always included |
| **commerce** | catalog_taxonomy | E-commerce, product classification |
| **news_engine** | news_raw, news_facts, news_posts | News aggregation, publishing |

## Embeddings Configuration

Brain supports multiple embedding backends:

| Type | Env Vars | Dimensions | Notes |
|------|----------|------------|-------|
| **OpenAI** | `EMBEDDER_TYPE=openai`, `OPENAI_API_KEY` | 1536 (small) / 3072 (large) | Recommended, no GPU needed |
| **Local** | `EMBEDDER_TYPE=local` | 768 | Requires sentence-transformers |

**Auto-selection:** If `OPENAI_API_KEY` is set and `EMBEDDER_TYPE` is not, OpenAI is used automatically.

## Technical Standards
- **Vector Search**: Optimized semantic search with mandatory re-ranking for quality.
- **Analytical Layer**: Use **DuckDB** for complex SQL analytics over large datasets.
- **gRPC-First**: All Brain operations should go through gRPC (proto-defined methods).

## gRPC Methods — ContextUnit ONLY

**All RPC methods accept `(ContextUnit) returns (ContextUnit)`.**

| Method | Payload Fields |
|--------|----------------|
| `Search` | `tenant_id`, `query_text`, `limit`, `source_types` |
| `Upsert` | `tenant_id`, `content`, `source_type`, `metadata` |
| `UpsertNewsItem` | `tenant_id`, `url`, `headline`, `item_type`, `summary` |
| `UpsertNewsPost` | `tenant_id`, `headline`, `content`, `agent`, `emoji` |
| `GetNewsItems` | `tenant_id`, `item_type`, `limit`, `since` |

### SDK Usage (Recommended)
```python
from contextunity.core import BrainClient

client = BrainClient(host="localhost:50051")
await client.search(tenant_id="abc", query_text="...")
await client.upsert_news_item(tenant_id="abc", url="...", headline="...")
```

### Adding New Methods
1. Add to `brain.proto`: `rpc NewMethod(ContextUnit) returns (ContextUnit);`
2. Create Pydantic model in `payloads.py`
3. Implement in `service.py` with payload validation
4. **Add SDK method** to `cu/core/sdk.py`

## Constraints
- **Multi-Tenant Isolation**: Data must be strictly partitioned by `tenant_id`.
- **Vector Dimensions**: Must match embedder model (1536 for OpenAI, 768 for local).
- **Latency**: Vector retrieval < 1s, Reranking < 500ms.
- **Persistence**: All writes must be idempotent.
- **No Local DBs**: Projects should NEVER have their own database. Use Brain.
