---
name: Brain Operations
description: Manage ContextBrain knowledge store, vectors, and graph.
---

# Brain Operations Skill

Use this skill to inspect and manage the Knowledge Store.

## Tools
- `psql` (built-in): Use to query `knowledge_nodes` and `knowledge_edges`.
- `brain_proto`: Reference `contextcore/protos/brain.proto` for RPC contracts.

## Common Tasks

### 1. Check Pending Verifications
```sql
SELECT count(*) FROM gardener_pending WHERE status = 'pending';
```

### 2. Inspect Knowledge Graph
```sql
SELECT * FROM knowledge_edges LIMIT 10;
```

### 3. Check Vector Index Status
```sql
SELECT * FROM pg_stat_user_indexes WHERE relname = 'knowledge_nodes_embedding_hnsw';
```
