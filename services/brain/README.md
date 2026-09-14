# ContextBrain

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE.md)

ContextBrain is the **knowledge storage and private ingestion service** of the [ContextUnity](https://github.com/ContextUnity) ecosystem. It owns vector search, canonical CellEdges, and typed Conversation History on PostgreSQL or SQLite.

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
export EMBEDDER_TYPE="openai"
export OPENAI_API_KEY="sk-..."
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
├── ingestion/                  # Private source normalization and CellEdge staging
├── payloads.py                 # Pydantic validation models
└── core/                       # Config, registry, interfaces
```

All modules follow the 400-Line Code Scale standard. The `BrainService` uses a mixin pattern for composable database operations.

---

## Core Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `POSTGRES_DSN` | — | PostgreSQL connection string (required) |
| `BRAIN_PORT` | `50051` | gRPC server port |
| `BRAIN_TENANTS` | — | Comma-separated allowed tenants |
| `EMBEDDER_TYPE` | auto | `openai` or `local` |
| `PGVECTOR_DIM` | `1536` | Vector dimensions (must match embedder) |
| `OPENAI_API_KEY` | — | Required for OpenAI embeddings |
| `REDIS_URL` | — | Embedding cache (optional, falls back to in-memory LRU) |
| `BRAIN_ENGRAM_VIEW_ENABLED` | `false` | Enable disposable, parent-pinned Engram Views |
| `BRAIN_ENGRAM_VIEW_STRUCTURED_CODEC_ENABLED` | `false` | Permit the structured TOON evidence codec for eligible Views |
| `CU_BRAIN_CONSOLIDATION_ENABLED` | `false` | Admit Brain-owned consolidation run planning |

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
is defined in [`contextunity.core.engrams`](../../packages/core/src/contextunity/core/engrams.py).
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

Positive evidence supports manifest-backed BrainCell (`brain_cell`) references
and exact, current CellEdge (`cell_edge_revision`) references. Every other
declared evidence kind, including `artifact`, fails closed as unavailable.
Purging a source physically removes Brain-owned Engram aggregates that
reference any of its current or historical manifest members, including
evidence-only references.

Internal storage operations for archive, reject, and Engram history exist, but
no public transport or privileged production caller exposes them. They are not
operator capabilities. Router exposes the explicit `brain_get_engram` read
operation.

## Engram Views

An Engram View is a derived, disposable projection of one canonical Engram
revision. It never replaces canonical Markdown or authorizes access on its own.
`BRAIN_ENGRAM_VIEW_ENABLED` and
`BRAIN_ENGRAM_VIEW_STRUCTURED_CODEC_ENABLED` both default to `false`; their
YAML paths are `engram_view.enabled` and
`engram_view.structured_codec_enabled`. If either YAML value and its matching
environment value are both set, they must agree or Brain fails startup.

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

## Consolidation Runs

`CU_BRAIN_CONSOLIDATION_ENABLED` and `consolidation.enabled` default to
`false`. `StartConsolidation` requires both `brain:write` and `admin:write`,
binds the durable run to the verified tenant, user, and project, and supports
only an exact operation-and-request replay. `GetConsolidationRun` requires
`brain:read` and is a read-only owner-scoped status query; it never dispatches,
polls, or curates.

With the Brain gate off, Brain records `gate_off`. A request with the Brain
gate on first performs a separate Worker capability read; a Worker gate-off
result also records `gate_off` without a Worker job, including for an empty
evidence set. Only when both gates are on does an empty closed evidence set
record `no_change` and avoid manufacturing an Engram. A non-empty request then
records `dispatch_pending` before starting `ConsolidationWorkflow` with the
stable run identity. The Brain gate does not enable the Worker gate or grant
Worker Curator access. If Brain cannot confirm the Worker start response, it
keeps that run `dispatch_pending` for the identical authenticated Start retry
to reattach the same Worker identity.

Operators use the Brain CLI surface only:

```bash
contextunity brain consolidate trigger --input REQUEST.json --url HOST --token "$CU_TOKEN"
contextunity brain consolidate status --run-id UUID --url HOST --token "$CU_TOKEN"
contextunity brain consolidate explain --run-id UUID --url HOST --token "$CU_TOKEN"
```

`trigger` validates a `ConsolidationRequest` and is the sole start or resume
operation. `status` and `explain` call only the read-only run query. The CLI
does not schedule consolidation or give Worker planning or Curator authority.

```yaml
# brain.yml
consolidation:
  enabled: true
```

Brain schema is installed through the Alembic revision chain. Operators run
`uv run alembic upgrade head` and do not hand-create Engram View or
consolidation-ledger tables.

---

## Further Reading

- **Full Documentation**: [ContextBrain on Astro Site](../../website/src/content/docs/brain/)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)
