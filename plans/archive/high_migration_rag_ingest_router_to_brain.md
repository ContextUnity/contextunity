# Migration Plan: RAG + Ingest from ContextRouter to ContextBrain

## Problem Statement

Currently, RAG retrieval, knowledge store, and ingestion logic are scattered across ContextRouter plans. These components should belong to ContextBrain (the RAG engine and knowledge store) to maintain clean architectural boundaries.

## Current State

### Files in router/ that belong to brain/:
- `high-postgres-pgvector-knowledge-store.md` - Postgres + pgvector knowledge store
- `high-postgres-cognee-transition.md` - Cognee KG transition
- `high-postgres-rerank-analysis.md` - Reranking for RAG
- `mid-vertex-rag-deployment.md` - RAG deployment

### Architectural Issue

ContextRouter should focus on:
- AI Gateway functionality
- Load balancing
- Smart routing (latency, cost, tier)
- Multi-provider LLM fallback
- Voice I/O (STT/TTS)

ContextBrain should own:
- RAG retrieval engine
- Knowledge store (Postgres + pgvector)
- Knowledge graph (Cognee)
- Ingestion pipelines
- Reranking strategies

## Migration Strategy

### Phase 1: File Migration (Immediate)

**Files moved:**
- ✅ `router/high-postgres-pgvector-knowledge-store.md` → `brain/high-postgres-pgvector-knowledge-store.md`
- ✅ `router/high-postgres-cognee-transition.md` → `brain/high-postgres-cognee-transition.md`
- ✅ `router/high-postgres-rerank-analysis.md` → `brain/high-postgres-rerank-analysis.md`
- ✅ `router/mid-vertex-rag-deployment.md` → `brain/mid-vertex-rag-deployment.md`

### Phase 2: Dependency Updates

Update references in remaining router/ plans:
- `high-unified-memory-architecture.md` - Update dependency paths
- `high-memory-cache-transition.md` - Update dependency paths
- `high-pro-postgres-memory-suite.md` - Update dependency paths

**Changes needed:**
```markdown
# Old
- `../core/high-postgres-pgvector-knowledge-store.md`

# New
- `../brain/high-postgres-pgvector-knowledge-store.md`
```

### Phase 3: ContextUnit Architecture Update

Update `ContextUnit Architecture.md` to clarify boundaries:

**ContextRouter** should NOT include:
- ❌ RAG retrieval
- ❌ Knowledge store
- ❌ Ingestion
- ❌ Reranking

**ContextBrain** should include:
- ✅ RAG retrieval engine
- ✅ Knowledge store (Postgres + pgvector)
- ✅ Knowledge graph (Cognee)
- ✅ Ingestion pipelines
- ✅ Reranking strategies

### Phase 4: Documentation Updates

Update:
- `/home/oleksii/Projects/cu/plans/readme.md` - Update component descriptions
- `/home/oleksii/Projects/cu/plans/router/readme.md` - Remove RAG references
- `/home/oleksii/Projects/cu/plans/brain/readme.md` - Add RAG/knowledge store descriptions

## Impact Analysis

### No Breaking Changes
- This is a **plan reorganization only** - no code changes required
- Existing code architecture remains unchanged
- Only affects planning documentation

### Benefits
- **Clearer architectural boundaries** - Router = transport, Brain = intelligence
- **Easier to understand** - New contributors can see what belongs where
- **Better maintainability** - Related plans are co-located
- **Consistent with ContextUnit vision** - Each service has clear responsibilities

## Success Criteria

- [x] RAG/Postgres files moved from router/ to brain/
- [ ] Dependency paths updated in all router/ plans
- [ ] ContextUnit Architecture.md updated with clear boundaries
- [ ] README files updated
- [ ] No broken cross-references

## Related Plans

- `brain/high-postgres-pgvector-knowledge-store.md` - Knowledge store schema
- `brain/high-postgres-cognee-transition.md` - KG extraction
- `brain/high-postgres-rerank-analysis.md` - Reranking strategies
- `brain/mid-vertex-rag-deployment.md` - RAG deployment

## Next Steps

1. Update dependency paths in router/ plans
2. Update ContextUnity Architecture.md
3. Update README files
4. Verify no broken cross-references
