# Rerank Analysis Plan (Postgres Retrieval)

## Purpose

Define a dedicated evaluation and implementation plan for reranking when Postgres is the primary RAG backend, without relying on Google/Vertex services.

## Scope

- Compare rerank strategies vs. no-rerank baseline.
- Establish operational and cost/latency tradeoffs.
- Define configuration switches and defaults.
- Keep the contextrouter engine multi-backend and cloud-agnostic.

## Current State (Baseline)

- Retrieval: hybrid search (pgvector + tsvector) + MMR.
- Rerank: currently uses Vertex AI Ranking API when enabled.
- Goal: disable Vertex rerank by default when using Postgres provider.

## Goals

- Provide a non-Google rerank option with predictable cost/latency.
- Preserve deterministic fallback (no-rerank) for debugging and low-latency flows.
- Make rerank optional and configurable via env/runtime settings.

## Strategies to Evaluate

### 1) No rerank (baseline)

- Use hybrid fusion + MMR + caps.
- Deterministic, cheapest, debuggable.

### 2) Local cross-encoder rerank

- Candidate libraries:
  - FlashRank (Python, cross-encoder models)
  - sentence-transformers cross-encoder variants
- Expected behavior:
  - Higher precision on top-k
  - Higher CPU/GPU cost and latency (per candidate pair)
- Notes:
  - Requires model weights stored locally
  - Best for 10–50 QPS with GPU, or lower QPS on CPU

### 3) Alternative rerank (future)

- Lightweight LLM rerank (local models) if needed.
- External services (OpenAI/Anthropic) if configured, but not default.

## Configuration (proposed)

- `RAG_RERANK_ENABLED=false` (default for Postgres)
- `RAG_RERANK_PROVIDER=vertex|flashrank|st` (default `vertex` only when using Vertex backend)
- `RAG_RERANK_MODEL=...` (model key when local reranker is used)
- `RAG_RERANK_CANDIDATE_K=50` (cap)
- `RAG_RERANK_TIMEOUT_MS=300`

## Metrics & Evaluation

### Offline

- NDCG@k, MRR@k, Recall@k on labeled query set.
- Compare:
  - hybrid+MMR
  - hybrid+MMR+rerank (local)
  - hybrid+MMR+vertex (reference only)

### Online (A/B)

- Latency p50/p95 per stage
- Rerank hit-rate (% of queries where rerank used)
- User feedback delta (if available)

## Risk & Mitigation

- **Latency spikes**: add timeouts, candidate caps, and fallbacks to no-rerank.
- **Resource cost**: define QPS thresholds and require GPU for cross-encoder at scale.
- **Quality regressions**: enforce rollout behind flags with parity logging.

## Deliverables

1. Rerank provider abstraction (local cross-encoder option)
2. Config flags for rerank selection
3. Bench harness for latency + quality
4. Documentation updates in `contextrouter-docs/rag.md` and `configuration.md`
