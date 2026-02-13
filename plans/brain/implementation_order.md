# ContextBrain Implementation Order

Part of **ContextUnity** — the unified AI ecosystem.

## 🚨 CRITICAL: gRPC is Required for Security

ContextToken/ContextUnit security model **requires** gRPC for token validation.
Without gRPC, direct DB access bypasses all security controls.

```
           ContextToken
               │
               ▼
┌──────────────────────────┐
│      Brain gRPC          │ ← Token validated here
│  BrainService.Search()   │
│  BrainService.GraphSearch│
└────────────┬─────────────┘
             │
             ▼
┌──────────────────────────┐
│    Postgres + pgvector   │
│    (knowledge_nodes)     │
└──────────────────────────┘
```

## Phase 1: Foundation ✅ COMPLETED

- [x] **Postgres Schema**: `knowledge_nodes`, `knowledge_edges`, `knowledge_aliases`
- [x] **Vector Support**: `pgvector` extension and HNSW indexing
- [x] **Taxonomy Table**: `catalog_taxonomy` with ltree + embeddings
- [x] **Ingestion Move**: Logic ported from Router to Brain
- [x] **Cognee Integration**: Entity extraction working

## Phase 2: gRPC Service 🔄 CRITICAL IN PROGRESS

Proto defined in `contextcore/protos/brain.proto`:

| RPC | Status | Description |
|-----|--------|-------------|
| `Search` | ✅ Proto | Semantic/Hybrid search |
| `GraphSearch` | ✅ Proto | Graph traversal |
| `GetPendingVerifications` | ✅ Proto | Gardener queue |
| `SubmitVerification` | ✅ Proto | Enrichment results |

**Implementation Tasks**:

| Task | Status | Priority |
|------|--------|----------|
| gRPC Server Skeleton | 📋 TODO | 🔴 HIGH |
| ContextToken Validation | 📋 TODO | 🔴 HIGH |
| Search Implementation | 📋 TODO | 🔴 HIGH |
| GraphSearch Implementation | 📋 TODO | High |
| Taxonomy CRUD via gRPC | 📋 TODO | Medium |

## Phase 3: Router Integration 📋 TODO

| Task | Status |
|------|--------|
| Router uses Brain gRPC | 📋 TODO |
| Gardener uses Brain gRPC | 📋 TODO |
| Remove direct DB access | 📋 TODO |
| Deprecate Vertex AI | 📋 TODO |

## Phase 4: Observability 📋 FUTURE

- [ ] Graph Stats Dashboard
- [ ] Re-indexing Jobs (Temporal)
- [ ] Token usage tracking

## Files Structure

```
contextbrain/
├── src/contextbrain/
│   ├── grpc/              # gRPC service implementation
│   │   ├── server.py      📋 TODO
│   │   └── brain_pb2*.py  (generated from proto)
│   ├── db/                # Database operations
│   │   ├── search.py      ✅ EXISTS
│   │   └── graph.py       ✅ EXISTS
│   └── security/          # Token validation
│       └── token.py       📋 TODO
└── migrations/
    ├── 0001_*.py          ✅ knowledge_nodes
    ├── 0002_*.py          ✅ gardener_pending
    └── 0003_*.py          ✅ taxonomy_embedding
```

## ContextUnity — FOREVER!
