---
title: "ContextBrain"
doc_type: guide
---

# ContextBrain

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](../../LICENSE)

ContextBrain is the tenant-scoped persistence, retrieval, graph, trace, and memory service of the [ContextUnity](https://github.com/ContextUnity) ecosystem. It owns canonical source revisions, vector search, CellEdges, and typed Conversation History on PostgreSQL or SQLite. Producer extensions own document loading, parsing, normalization, and publication orchestration; Brain validates and stores normalized source commands through its authenticated API.

> **Canonical architecture & invariants:** [ContextBrain architecture](../../docs/architecture/brain-service.md), [Cell-source lifecycle](../../docs/architecture/cell-source-lifecycle.md).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`BrainService`](src/contextunity/brain/service/brain_service.py) | Unified Brain gRPC servicer |
| [`PostgresBrainStore`](src/contextunity/brain/storage/postgres/store/__init__.py) | PostgreSQL + pgvector + RLS production store |
| [`SqliteBrainStore`](src/contextunity/brain/storage/sqlite/store.py) | Local SQLite parity store (`768`-d default) |
| [`BrainConfig`](src/contextunity/brain/core/config/main.py) | Typed C0 Brain configuration |

---

## What is it for?

- **Knowledge backends** — store and retrieve tenant-scoped knowledge for applications
- **Product catalogs** — taxonomy, enrichment, and semantic search
- **Memory systems** — typed Conversation History and BrainCell memory for AI agents
- **News aggregation** — fact storage and deduplication

---

## Quick Start

### Database Setup

```bash
createdb brain
psql brain -c "CREATE EXTENSION IF NOT EXISTS vector;"
psql brain -c "CREATE EXTENSION IF NOT EXISTS ltree;"
export POSTGRES_DSN="postgres://user:pass@localhost:5432/brain"
uv run alembic upgrade head
```

### Running the Service

```bash
export CU_BRAIN_EMBEDDING_PROVIDER="onnx" # default: local ONNX EmbeddingGemma (768-d)
uv run python -m contextunity.brain
```

### Running Tests

```bash
uv run --package contextunity-brain pytest
```

---

## Architecture

```
src/contextunity/brain/
├── service/                    # gRPC service handlers & server
│   ├── handlers/               # Domain-specific: knowledge, memory, taxonomy, commerce, news, traces
│   └── interceptors.py         # BrainPermissionInterceptor (RLS enforcement)
├── storage/postgres/           # PostgreSQL + pgvector (primary store)
│   ├── store/                  # Modular mixins (search, graph, conversation history)
│   └── schema.py               # DDL definitions
├── source_lifecycle/           # Canonical source revision validation and persistence
├── payloads.py                 # Pydantic validation models
└── core/                       # Config, registry, interfaces
```

All modules follow the 400-Line Code Scale standard. The `BrainService` uses a mixin pattern for composable database operations.

---

## Core Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `POSTGRES_DSN` | — | PostgreSQL connection string; required by standalone `contextbrain serve` (`contextunity local up` uses SQLite at `CU_BRAIN_SQLITE_PATH`, default `<config dir>/db/brain.sqlite3`) |
| `BRAIN_PORT` | `50051` | gRPC server port |
| `BRAIN_HOST` | `0.0.0.0` | gRPC bind address |
| `CU_BRAIN_EMBEDDING_PROVIDER` | `onnx` | `onnx`, `openai`, `ollama`, `vllm`, `sentence_transformers`, or `deterministic` (requires `CU_BRAIN_DEBUG=true`) |
| `PGVECTOR_DIM` / `CU_BRAIN_EMBEDDING_DIMENSION` | `768` | Vector dimensions (`postgres.vector_dim` must equal `embeddings.dimension`) |
| `CU_BRAIN_EMBEDDING_ENDPOINT` | — | Complete HTTP embeddings endpoint for `openai`, `ollama`, or `vllm` |
| `CU_BRAIN_EMBEDDING_API_KEY` | — | Credential for external HTTP embedding providers |
| `BRAIN_ENGRAMS_ENABLED` | `false` | Enable curated Markdown Engrams |
| `BRAIN_ENGRAM_VIEW_ENABLED` | `false` | Enable disposable, parent-pinned Engram Views |

---

## Multi-Tenant Security

ContextBrain enforces multi-layer tenant isolation via PostgreSQL Row-Level Security (RLS). Every database operation sets session scope before query execution:
```sql
SET LOCAL app.current_tenant = '{tenant_id}';
```
Only the `brain_admin` role can bypass RLS (used by Brain Admin / ContextForge dashboard access).

---

## Memory Architecture

| Type | Storage | Description |
|------|---------|-------------|
| **Semantic** | `cells` (pgvector / sqlite-vec) | Long-term BrainCells with vector embeddings |
| **Conversation History** | `conversation_records` | Typed bounded tenant/user/session history |
| **BrainCells** | `cells` (Postgres) | Durable facts, preferences, and documentation |
| **Embedding Cache** | Redis (optional) | Avoids redundant API calls; falls back to LRU (2048 entries) |

---

## Curated Engrams

Engrams are curated, source-backed Brain records. Their public payload contract
is defined in [contextunity.core.engrams](../../packages/core/src/contextunity/core/engrams.py).
`BRAIN_ENGRAMS_ENABLED` and `engrams.enabled` resolve to the same Brain gate;
the default is off. Enable the feature explicitly with a consistent environment
or Brain configuration value.

Curating requires both `brain:write` and `admin:write`. Reading requires
`brain:read`; every read and write verifies the bearer tenant, user, and
project binding. A successful curation is `active` and `provisional` only when
eligible. Manual submitted confidence is capped at an effective confidence of
`0.5`; the submitted confidence remains in the record.

The public `ProposeEngram` RPC creates a `draft` with
`review_required` eligibility. With the gate enabled, the Curator owns the
explicit proposal, curation, and read flow; it does not use Conversation
History or session history as Engram evidence.

`operation_id` supports a retry only when the command digest is identical; a
different digest for the same operation fails. Corrections name both
`previous_engram_id` and `expected_revision`. Brain checks referenced source
currentness during curation, read, and replay.

Evidence supports manifest-backed BrainCell (`brain_cell`) references and exact,
current CellEdge (`cell_edge_revision`) references. User-owned Engrams also cite
`brain_synapse`, `execution_trace`, `final_verdict`, `debug_case`, and
`execution_trace_artifact` references, which Brain resolves to an owner receipt.
Any other kind, or a reference that is not current and authorized, is rejected.
Each CellEdge reference is stored with a receipt bound to the verified subject;
an Engram View serves that evidence only while the receipt matches the current
edge, endpoints, and sources.
Purging a source physically removes Brain-owned Engram aggregates that
reference any of its current or historical manifest members, including
evidence-only references.

Replaying a committed service curation is refused once its cited edge or source
has changed; submit a new curation with current evidence. A draft stored before
proposals wrote receipts can still be replayed, but it has no View until it is
curated. A keyed Synapse reward is refused while `metadata.processed_reward_events`
is not a list of strings; repair that key first.

Internal storage operations for archive, reject, and Engram history exist, but
no public transport or privileged production caller exposes them. They are not
operator capabilities. Router exposes the explicit `brain_get_engram` read
operation.

## Engram Views

An Engram View is a derived, disposable projection of one canonical Engram
revision. It never replaces canonical Markdown or authorizes access on its own.
`BRAIN_ENGRAM_VIEW_ENABLED` defaults to `false`; its YAML path is
`engram_view.enabled`. When both YAML and the matching environment value are
set, they must agree or Brain fails startup. View evidence sections are typed
JSON and invalid derived rows are unavailable until a later curation rebuilds
the projection.

Brain exposes typed `GetEngramView`, `FocusEngramView`, `ExpandEngramView`, and
`GetEngramViewCells` RPCs and matching SDK methods. Every request pins the
exact parent `engram_id`, `expected_revision`, `expected_source_hash`, and
`expected_content_hash`, and carries a narrowing `SearchScope`. Focus selects
one bounded line, expansion selects one declared evidence reference, and cell
reads select at most 128 declared BrainCell identifiers. A View response is
valid only when those pins still match; unavailable is an absence, not a stale
or partial View.

Router separately authorizes the canonical Markdown read before using it as a
fallback. A missing or rejected View never permits stale Markdown fallback.
View generation is best effort after canonical persistence, so its derived
status is disposable and does not change the canonical Engram lifecycle.

## Further Reading

- **Full Documentation**: [ContextBrain Docs](../../docs/architecture/brain-service.md)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)
