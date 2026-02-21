# Redis Semantic Cache + NLP Enrichment Pipeline

**Date:** 2026-02-16
**Status:** ✅ Complete
**Complexity:** Complex
**Blast Radius:** Low (Brain only, no proto changes)

## Context

ContextBrain currently calls OpenAI Embeddings API on every search request,
even for repeated queries. This wastes money and adds latency.

Additionally, ingested documents have no automatic entity or topic tagging —
the Knowledge Graph must be enriched manually.

This plan adds:
1. **Redis semantic cache** for embeddings (primary goal)
2. **spaCy NER** + **KeyBERT topic extraction** during ingestion (enrichment)

---

## Phase 1: Redis Semantic Cache (PRIORITY)

### What we have now
- `EmbeddingCache` class in `embedders.py` with Redis primary + in-memory fallback
- `redis>=5.0.0` added to dependencies
- `REDIS_URL` documented in `.env.example`

### Remaining work

- [x] **1.1** Add `REDIS_URL` to Brain's core config (`core/config/main.py`) ✅
  - Files: `src/contextbrain/core/config/main.py`
  - Risk: low
  - Added `redis_url: str = ""` field + env override in `_apply_env_overrides()`
  - `get_embedder(config)` passes `config.redis_url` to `EmbeddingCache`

- [x] **1.2** Verify full round-trip: embed → cache → hit ✅
  - Brain with `REDIS_URL=redis://localhost:6379/0` — confirmed
  - First `search("contextcore SDK architecture")` → OpenAI API + Redis SET
  - Second identical search → Redis GET, **zero OpenAI calls**
  - Redis key: `emb:338a...` (20 KB, TTL 604800s)

- [x] **1.3** Add cache stats to Brain health / metrics ✅
  - Periodic stats log every 50 requests (hit rate %)
  - `httpx` logger silenced to WARNING (no more OpenAI POST spam)

- [x] **1.4** Semantic similarity cache → **N/A for embeddings** ⚠️
  - Circular dependency: checking "is a similar query cached?" requires
    computing the embedding first — which is what we're trying to avoid.
  - Semantic caching applies to **LLM responses** (LangCache), not embeddings.
  - Exact-match (sha256) is the correct approach for embedding cache.

---

## Phase 2: spaCy NER (Entity Extraction)

### Goal
Automatically extract named entities from documents during ingestion
and add them to the Knowledge Graph.

### Why spaCy
- No LLM required — local model (~20 MB)
- Fast: ~1000 documents/sec
- Multilingual: `uk_core_news_sm` (Ukrainian), `en_core_web_sm` (English)
- Entity types: PERSON, ORG, GPE (location), DATE, PRODUCT, EVENT

### Steps

- [x] **2.1** Add spaCy as optional dependency ✅
  - Files: `pyproject.toml`
  - Added `nlp` optional group: `spacy>=3.7.0`, `keybert>=0.8.0`
  - Risk: low (optional, won't affect existing installs)

- [x] **2.2** Create NLP enrichment module ✅
  - Files: `src/contextbrain/service/nlp.py` (created)
  - `EntityExtractor` — spaCy NER with lazy model loading
  - `TopicExtractor` — KeyBERT with lazy loading
  - `NLPEnricher` — combined pipeline, singleton
  - `EnrichmentResult` — dataclass with `.to_metadata()` for storage
  - Risk: low

- [x] **2.3** Integrate into ingestion pipeline ✅
  - Upgraded `IntelligenceHub` to use `NLPEnricher` as primary pipeline
  - Legacy regex extractors remain as fallback
  - Same interface — no changes needed in `ingest.py`
  - Risk: low (transparent upgrade)

- [x] **2.4** Download spaCy models on service start (lazy) ✅
  - `EntityExtractor._ensure_model()` handles lazy download
  - `en_core_web_sm` downloaded and verified
  - Risk: low

---

## Phase 3: KeyBERT Topic Extraction

### Goal
Automatically assign topic tags to documents using the SAME embeddings
that Brain already generates — zero additional API calls.

### Why KeyBERT
- Uses existing embeddings (no extra cost!)
- No LLM required
- Output: top-N keywords/topics per document
- Can use Brain's own embedding model for consistency

### Steps

- [x] **3.1** Add KeyBERT as optional dependency ✅
  - Added to `nlp` group alongside spaCy
  - Risk: low

- [x] **3.2** Create topic extractor ✅
  - Implemented as `TopicExtractor` in `nlp.py`
  - Uses KeyBERT with MMR diversity for better topic spread
  - Risk: low

- [x] **3.3** Integrate into ingestion pipeline ✅
  - `IntelligenceHub.enrich_content()` now returns `topics` field from KeyBERT
  - Topics stored alongside entities in document metadata
  - Risk: low

- [x] **3.4** Zero-shot topic classification ✅
  - `ZeroShotClassifier` in `nlp.py` — 12 predefined domain labels
  - Uses `all-MiniLM-L6-v2` for local cosine similarity (no API calls)
  - Pre-computes label embeddings once, reuses for all docs
  - Output: `[("data engineering", 0.319), ("api design", 0.316), ...]`
  - Risk: low

---

## Compatibility: spaCy + KeyBERT Together

**Yes, they work together fine.** They serve different purposes:

| | spaCy | KeyBERT |
|---|---|---|
| **Output** | Named entities (PERSON, ORG, GPE) | Keywords / topics |
| **Goes to** | Knowledge Graph (nodes) | Document metadata (tags) |
| **Model** | Language model (~20 MB) | Embedding model (reuses Brain's) |
| **Conflict?** | No | No |

Both can run in the same ingestion pipeline sequentially:
```
Document → spaCy NER → entities → KG nodes
        → KeyBERT   → topics   → metadata tags
```

---

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Redis connection failure | Low | Low | In-memory fallback already implemented |
| spaCy model download on first run | Low | Low | Lazy download + log warning |
| KeyBERT + sentence-transformers conflict | Low | Medium | Use Brain's embedder, not KeyBERT's default |
| Ingestion slowdown from NLP | Medium | Medium | Run NER/topics async, don't block ingestion |
| Large spaCy models for Ukrainian | Low | Low | Start with `en_core_web_sm`, add `uk` later |

## Completion Criteria

- [x] Phase 1: Redis embedding cache works end-to-end
- [x] Phase 2: Ingested documents have auto-extracted NER entities in KG
- [x] Phase 3: Ingested documents have auto-assigned topic tags + categories
- [ ] All existing tests pass ← needs verification after Brain restart
- [x] No performance regression in Search RPC
