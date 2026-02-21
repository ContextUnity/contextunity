# GraphSearch RPC

**Status:** Phase 1-2 Complete ✅  
**Service:** ContextBrain (gRPC)  
**Priority:** Medium  

## What

A dedicated gRPC RPC method that allows clients (primarily Router) to traverse the Knowledge Graph stored in Brain's PostgreSQL.

Unlike the existing vector `Search` RPC (which does semantic similarity), `GraphSearch` performs **structural graph traversal** — starting from one or more known entity IDs and walking edges up to N hops.

## Why

1. **Structured reasoning.** Some queries require following explicit relationships (e.g., "what colors does Nike Air Max come in?") rather than semantic similarity.
2. **RLM matching support.** The Matcher graph in Router needs to resolve brand→product, color→product, gender→product edges for multi-factor decomposition. Currently `data_loaders.py` fetches edges via `client.query_edges()`, but there's no dedicated GraphSearch with hop control.
3. **Graph-powered RAG enrichment.** The RAG pipeline already injects `graph_facts` from taxonomy concepts. A proper GraphSearch RPC would allow richer multi-hop fact discovery.

## Implementation (Phase 1-2)

### Proto definition (brain.proto) ✅
Already defined:
```protobuf
rpc GraphSearch (ContextUnit) returns (ContextUnit);
```

### Payload (payloads.py) ✅
```python
class GraphSearchPayload(BaseModel):
    tenant_id: str
    entrypoint_ids: list[str]       # Starting node IDs
    max_hops: int = 2               # 1-10, traversal depth limit
    allowed_relations: list[str]    # Filter: only traverse these edge types
    max_results: int = 200          # 1-1000, edge cap
```

### Response
Returns a `ContextUnit` with payload containing:
- `nodes`: list of discovered graph nodes (id, node_kind, source_type, title, content[:500], taxonomy_path, metadata)
- `edges`: list of traversed edges (source_id, target_id, relation, weight, depth)

### Storage layer ✅
```
contextbrain/storage/postgres/kg_queries.py    → graph_search() — recursive CTE query
contextbrain/storage/postgres/store/graph.py   → GraphMixin.graph_search() — pool wrapper
```

### Handler ✅
```
contextbrain/service/handlers/knowledge.py     → KnowledgeHandlersMixin.GraphSearch()
```

### SDK mixin ✅
```
contextcore/sdk/brain/knowledge.py             → KnowledgeMixin.graph_search()
```
Supports both gRPC and local modes.

## Dependencies

- Brain's PostgreSQL graph schema (`knowledge_nodes`, `knowledge_edges` tables) — already exists
- `contextcore.exceptions.StorageError` for error handling
- `grpc_error_handler` decorator from `contextcore.exceptions`

## Remaining phases

- [x] **Phase 1:** Proto (existed), handler, storage query — ✅ implemented
- [x] **Phase 2:** `BrainClient.graph_search()` SDK mixin — ✅ implemented
- [ ] **Phase 3:** Wire Router's `data_loaders.py` to use `graph_search()` instead of raw `query_edges()`

## Out of scope

- Graph visualization (ContextView responsibility)
- Graph mutations through this RPC (use existing `CreateKGRelation`)
