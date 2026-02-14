# Agent Memory System — v2 Architecture Plan (Consolidated)

> **Status**: PLAN  
> **Created**: 2026-02-13  
> **Scope**: Brain, Router, Core SDK  

---

## 0. Prior Plan Consolidation

This document **supersedes and consolidates** all previous memory-related plans.
After this plan is adopted, all listed originals should be considered archived references only.

### Consolidated Plans

| # | Plan | Location | What It Covered | Status in v2 |
|---|------|----------|-----------------|---------------|
| 1 | **Unified Memory Architecture (5-Layer)** | `../router/high_unified_memory_architecture.md` | Original 5-layer design, MemoryManager interface, schema sketches | ✅ **Merged** — architecture retained, gaps fixed |
| 2 | **Memory + Cache Transition** | `../archive/high_memory_cache_transition.md` | Redis semantic cache, pro rollout, multi-tenant cache keys | ✅ **Merged** — Redis now under Brain, cache key design adopted |
| 3 | **Pro Postgres Memory Suite** | `../router/high_pro_postgres_memory_suite.md` | Pro tier packaging, flag-based enablement | ⚠️ **Absorbed** — no separate "Pro" tier; memory is always-on |
| 4 | **Knowledge Architecture** | `../brain/knowledge_architecture.md` | Brain schema overview, Cognee KG integration | ✅ **Referenced** — semantic layer stable, this plan adds memory layers |
| 5 | **Unified Memory Governance** | `../net/unified_memory_governance.md` | Tenant isolation, access policies, provenance | ✅ **Merged** — governance rules incorporated into Section 3 |
| 6 | **Postgres+pgvector Knowledge Store** | `../archive/high_postgres_pgvector_knowledge_store.md` | Full Vertex→Postgres migration, hybrid search SQL | ✅ **Referenced** — foundation complete, no changes needed |

### What Was Missed in Prior Plans

| Gap | Details | Fixed In |
|-----|---------|----------|
| **BrainClient SDK has no memory methods** | `add_episode()`, `upsert_fact()`, `get_recent_episodes()`, `get_user_facts()` were never added to the SDK despite Brain handlers and storage existing | Section 7 |
| **`user_facts` table has no `tenant_id` column** | Schema creates `user_facts` with PK `(user_id, fact_key)` but no tenant isolation — user IDs could collide across tenants | Section 5.4 |
| **`tool_skills` table never created** | Procedural memory planned a `tool_skills` table but it was never added to `_core_schema()` or any migration | Section 5.5 |
| **`MemoryManager.compile_context()` returns placeholders** | Episodic: hardcoded `"(Session history placeholder)"`, Entity: commented out entirely | Section 7 |
| **`record_episode()` silently fails** | Does `hasattr(self.brain, "add_episode")` → False → calls `self.brain.memorize()` which doesn't exist either | Section 7 |
| **No read RPCs for episodes/facts** | Proto has `AddEpisode` and `UpsertFact` (writes) but no `GetRecentEpisodes` or `GetUserFacts` (reads) | Section 6 |
| **Redis is orphaned in Router** | `RedisProvider` in Router has no tenant isolation, no trace correlation, invisible to Admin | Section 2.2, 8 |
| **No local trace storage** | Traces only in Langfuse Cloud; Admin can't query interaction history via gRPC | Section 2.3, 5.1 |
| **Retention/distillation never implemented** | Original plan specified 30-day episodic retention + fact distillation via background agent — no code exists | Section 5.6 |
| **Semantic cache key spec not connected** | `high_memory_cache_transition.md` defined excellent cache key patterns but no code references them | Section 8 |

---

## 1. Problem Statement

The 5-layer memory plan was written. DB schema was created. Brain gRPC handlers exist.
**But agents don't actually remember anything.**

### Root Cause: 3 Broken Chains

```
  Router MemoryManager ──X──> BrainClient SDK ──X──> Brain gRPC Handler ──✓──> Postgres
   (has add_episode())        (MISSING method)        (handler works)         (table works)
```

1. **BrainClient SDK** has no `add_episode()`, `upsert_fact()`, `get_recent_episodes()`, `get_user_facts()`
2. **MemoryManager.compile_context()** returns hardcoded placeholder strings instead of real data
3. **Redis memory tools** are session-scoped ephemeral cache (TTL 1hr) — not persistent memory

### Current State Audit

| Layer | Proto RPC | Brain Handler | Brain Storage | BrainClient SDK | Router Usage |
|-------|-----------|---------------|---------------|-----------------|--------------|
| Semantic | `Search`, `Upsert`, `QueryMemory` | ✅ | ✅ | ✅ (`search`, `upsert`) | ✅ RAG graph uses it |
| Episodic | `AddEpisode` | ✅ | ✅ `episodic_events` | ❌ Missing | ❌ Silent no-op |
| Entity | `UpsertFact` | ✅ | ✅ `user_facts` | ❌ Missing | ❌ Silent no-op |
| Procedural | `Upsert` (source_type=procedural) | ✅ | ✅ | ✅ | ⚠️ Indexes but never searches by intent |
| Working | N/A (Redis) | N/A | N/A | N/A | ⚠️ Ephemeral KV, not real memory |

---

## 2. Architecture Design

### 2.1 Core Principle: Agent Memory ≠ RAG

Agent Memory (episodic, entity, procedural) is a **separate concern** from domain-specific graphs.
Each graph accesses the domain it needs, but the **memory tools** are universal.

### 2.1.1 Where Cognee Fits

**Cognee** is Brain's **Knowledge Graph extraction engine** — it runs at **ingestion time**, not at query time.

```
  Document → Brain Ingestion Pipeline → Cognee KG Extraction → knowledge_nodes + knowledge_edges
                                                ↑
                                           Brain-owned
                                        (not Router, not agent tool)
```

- Lives in `contextbrain/ingestion/rag/stages/cognee_kg.py` and `contextbrain/storage/graph/cognee.py`
- Extracts entities and relations from unstructured text → persists as `knowledge_edges`
- Enables **GraphRAG** at retrieval time (Router traverses the graph Brain built)
- **Not an agent memory operation** — this is corpus ingestion, part of Semantic Memory layer
- Configurable: `cognee_enabled: bool = True` in IngestionSettings

Cognee is stable and working. This plan doesn't change anything about it.

### 2.1.2 Where Reranking Fits

**Reranking** is a **Router-side retrieval pipeline step** — it's part of the RAG graph, not a standalone tool.

```
  User Query → Router RAG Graph
                  │
                  ├── 1. Query Analysis
                  ├── 2. Brain.search() → hybrid (pgvector + tsvector)
                  ├── 3. Brain.graph_search() → KG traversal (Cognee-built graph)
                  ├── 4. MMR diversification (Router, Python)
                  ├── 5. Cross-encoder rerank (Router, optional) ← *** HERE ***
                  ├── 6. Trim to final_k
                  └── 7. Synthesis (LLM generation)
```

- Lives in `contextrouter/modules/retrieval/rag/ranking.py` and `rerankers/`
- **Not a tool** — internal pipeline step, invisible to agents
- **Not a Brain operation** — Brain returns raw candidates, Router reranks
- Config: `RERANKING_ENABLED=false` (off by default, optional cross-encoder)
- Available rerankers: Vertex AI Ranking API, Cohere, FlashRank (pluggable via `rerank_provider`)

**Design decision**: Reranking stays in Router because:
1. It's query-context-dependent (needs the user query + retrieved docs together)
2. Different graphs may want different reranking strategies
3. Brain is storage — it returns candidates, Router applies intelligence

```
┌─────────────────────────────────────────────────────────────────┐
│                     BRAIN (Single Postgres)                      │
│                                                                  │
│  Schema: public (core)                                           │
│  ├── knowledge_nodes      ← Semantic Memory (RAG corpus, KG)    │
│  ├── knowledge_edges      ← Graph relations                     │
│  ├── knowledge_aliases    ← Entity resolution                   │
│  ├── episodic_events      ← Agent Memory: conversation journal  │
│  ├── user_facts           ← Agent Memory: persistent user facts │
│  ├── agent_traces         ← NEW: local trace log                │
│  │                                                               │
│  Schema: commerce (tenant-scoped)                                │
│  ├── catalog_taxonomy     ← Commerce taxonomy                   │
│  ├── dealer_products      ← Product catalog                     │
│  │                                                               │
│  Schema: news_engine (tenant-scoped)                             │
│  ├── news_raw             ← Raw harvested news                  │
│  ├── news_facts           ← Verified facts                      │
│  └── news_posts           ← Generated posts                     │
│                                                                  │
│  Redis (part of Brain, not separate)                             │
│  ├── wm:{tenant}:{session}:*   ← Working Memory (hot state)     │
│  ├── sc:{tenant}:*             ← Semantic cache                 │
│  └── lg:{tenant}:{thread}:*    ← LangGraph checkpoints          │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 Why Redis Should Be Part of Brain

**Current**: Redis is a random dependency of Router. `RedisProvider` lives in `contextrouter.modules.providers.redis`.

**Problem**:
- Redis is **storage** (working memory, cache) — that's Brain's domain
- If Commerce or Worker need session cache, they'd have to duplicate Redis logic
- No tenant isolation enforcement
- No trace_id correlation
- No admin visibility into hot state

**Solution**: Redis becomes Brain's cache tier, accessed via `BrainClient`:

```python
# ❌ CURRENT — Router owns Redis directly
from contextrouter.modules.providers.redis import RedisProvider
redis = RedisProvider(host="localhost")
await redis.set("my_key", "value")

# ✅ TARGET — Brain provides Working Memory via SDK
from contextcore import BrainClient
brain = BrainClient(host="brain:50051")
await brain.set_working_memory(tenant_id="nszu", session_id="s1", key="prefs", value={"lang": "uk"})
await brain.get_working_memory(tenant_id="nszu", session_id="s1", key="prefs")
```

Benefits:
- Single tenant-scoped storage API
- Brain enforces isolation (no tenant can read another's session)
- Admin can inspect working memory via gRPC/AdminService
- LangGraph checkpointer can use Brain's Redis, not its own
- Graceful degradation: Brain can fall back to Postgres if Redis is unavailable

### 2.3 Where Traces Are Stored

**Current state**:
- **Langfuse Cloud** — LLM-specific traces (prompts, completions, costs, RAG spans)
- **Application logs** (stdout/journald) — unstructured service logs
- **Nowhere persistent locally** — no local trace storage for admin/debug

**Problem**: Admin service has no way to read back interaction history or agent decisions.

**Solution**: Add `agent_traces` table to Brain for local trace persistence:

```sql
CREATE TABLE IF NOT EXISTS agent_traces (
    id              UUID PRIMARY KEY,          -- trace_id from ContextUnit
    tenant_id       TEXT NOT NULL,
    user_id         TEXT NULL,
    session_id      TEXT NULL,
    
    -- What graph/agent ran
    graph_name      TEXT NOT NULL,              -- 'rag_retrieval', 'commerce', 'contextmed'
    agent_name      TEXT NULL,                  -- 'dispatcher', 'gardener', 'showrunner'
    
    -- What happened (human-readable summaries)
    input_summary   TEXT NULL,                  -- User query (truncated 500 chars)
    output_summary  TEXT NULL,                  -- AI response (truncated 500 chars)
    
    -- Machine-readable telemetry
    provenance      TEXT[] DEFAULT '{}',         -- ContextUnit.provenance snapshot
    chain_of_thought JSONB DEFAULT '[]',        -- ContextUnit.chain_of_thought snapshot
    tool_calls      JSONB DEFAULT '[]',         -- [{tool, args_summary, result_summary, latency_ms}]
    retrieval_info  JSONB DEFAULT '{}',         -- {queries: [], doc_count: int, sources: []}
    
    -- Token/permission audit
    token_id        TEXT NULL,                  -- ContextToken.token_id
    permissions_used TEXT[] DEFAULT '{}',       -- Which permissions were actually exercised
    
    -- Metrics
    token_usage     JSONB DEFAULT '{}',         -- {prompt_tokens, completion_tokens, model}
    duration_ms     INTEGER NULL,
    cost_usd        DOUBLE PRECISION DEFAULT 0.0,
    
    -- Status
    status          TEXT NOT NULL DEFAULT 'running', -- running, completed, error
    error_message   TEXT NULL,
    
    -- Security events (from Shield)
    security_flags  JSONB DEFAULT '[]',         -- [{flag, severity, decision}]
    
    -- Links
    episode_id      UUID NULL,                  -- → episodic_events.id (if episode was created)
    langfuse_url    TEXT NULL,                  -- Direct link to Langfuse trace
    
    -- Extensible
    metadata        JSONB DEFAULT '{}',
    
    -- Timestamps
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at    TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS agent_traces_tenant_idx    ON agent_traces (tenant_id);
CREATE INDEX IF NOT EXISTS agent_traces_user_idx      ON agent_traces (user_id);
CREATE INDEX IF NOT EXISTS agent_traces_session_idx   ON agent_traces (session_id);
CREATE INDEX IF NOT EXISTS agent_traces_started_idx   ON agent_traces (started_at DESC);
CREATE INDEX IF NOT EXISTS agent_traces_graph_idx     ON agent_traces (graph_name);
CREATE INDEX IF NOT EXISTS agent_traces_status_idx    ON agent_traces (status);
CREATE INDEX IF NOT EXISTS agent_traces_token_idx     ON agent_traces (token_id);
```

This gives Admin 3 sources:
1. **Langfuse** — detailed LLM token-level traces (external SaaS)
2. **`agent_traces`** — structured local trace log readable via gRPC (for admin UI)
3. **`episodic_events`** — what the agent "remembers" from interactions

Langfuse `trace_id` is shared with `agent_traces.id` for cross-reference.

### 2.4 Episode / Trace / Fact — Three Distinct Outputs

> See also: `../router/trace_handling_architecture.md` for the full implementation plan.

The `reflect_interaction()` node (mandatory END node) produces three outputs:

```
reflect_interaction() → 3 outputs:
│
├── 1. EPISODE → episodic_events table
│   Purpose:  Agent memory — "what I should remember"
│   Content:  Curated natural-language summary
│   Audience: Agents (via compile_context + vector search)
│   Embedding: YES (pgvector HNSW for semantic recall)
│   Retention: Long-term (user memory)
│   Example:  "User asked about metformin side effects. 
│              Provided GI effects, lactic acidosis warning."
│
├── 2. TRACE → agent_traces table
│   Purpose:  Ops telemetry — "what happened end-to-end"
│   Content:  Full telemetry: tools, tokens, latency, security
│   Audience: Admin/Ops (via gRPC GetTraces, Admin UI)
│   Embedding: NO (SQL queries + indexes only)
│   Retention: TTL-based (30–90 days)
│   Example:  {graph: "rag_retrieval", tool_calls: [...], 
│              token_id: "tok_abc", cost_usd: 0.002, ...}
│
└── 3. FACTS → user_facts table (optional, LLM-driven)
    Purpose:  Persistent user profile — "what I know about user"
    Content:  Key-value pairs (preferences, constraints)
    Audience: Agents (via compile_context at conversation start)
    Embedding: NO (exact key lookup)
    Retention: Indefinite (until explicitly deleted)
    Example:  language=uk, specialty=endocrinology
```

**Why separate?**

| Aspect | Episode | Trace |
|--------|---------|-------|
| Purpose | Agent memory | Ops telemetry |
| Visible to agents? | YES | NO |
| Embedded? | YES | NO |
| Contains tool_calls? | NO | YES |
| Contains token_id? | NO | YES |
| Contains cost_usd? | NO | YES |
| Contains security_flags? | NO | YES |
| PII risk | Minimal (curated text) | Higher (tool I/O snapshots) |
| Deletion scope | User data request | Ops retention policy |

If we merged them, episodes would be polluted with ops telemetry that confuses agents (token_ids, latency histograms), and traces would need embeddings they don't need.

### 2.5 Token Enforcement for Memory Operations

> See `../router/trace_handling_architecture.md` Section 2 for the full token flow.

**Invariant**: Every interaction with Brain MUST carry and verify a ContextToken.

| Operation | Required Permission | Where Token Comes From |
|-----------|-------------------|----------------------|
| `brain.get_recent_episodes()` | `memory:read` | `state["access_token"]` |
| `brain.add_episode()` | `memory:write` | `state["access_token"]` |
| `brain.upsert_fact()` | `memory:write` | `state["access_token"]` |
| `brain.get_user_facts()` | `memory:read` | `state["access_token"]` |
| `brain.log_trace()` | `trace:write` | `state["access_token"]` |
| `brain.search()` | `brain:read` | `state["access_token"]` |

Token is minted at the gRPC boundary in `dispatcher_service.py` and flows through the graph via `state["access_token"]`. Each memory tool and MemoryManager method verifies the token before calling Brain.

---

## 3. Separation of Concerns: Each Graph, Its Own Domain

```
┌──────────┐    ┌───────────┐    ┌───────────┐    ┌──────────────┐
│   RAG    │    │ Commerce  │    │ PinkPony  │    │  Dispatcher  │
│  Graph   │    │  Graph    │    │  Graph    │    │   Agent      │
└────┬─────┘    └─────┬─────┘    └─────┬─────┘    └──────┬───────┘
     │                │                │                  │
     │ search()       │ taxonomy()     │ news_{r/f/p}()   │ ALL tools
     │ upsert()       │ products()     │ dedup()          │ including
     │                │                │                  │ memory tools
     ▼                ▼                ▼                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                      BrainClient SDK                            │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────────────────┐ │
│  │ KnowledgeMixin│ │ CommerceMixin│ │    MemoryMixin (NEW)    │ │
│  │  .search()   │ │  .taxonomy() │ │ .add_episode()          │ │
│  │  .upsert()   │ │  .products() │ │ .get_recent_episodes()  │ │
│  │  .kg_rel()   │ │              │ │ .upsert_fact()          │ │
│  └──────────────┘ └──────────────┘ │ .get_user_facts()       │ │
│  ┌──────────────┐ ┌──────────────┐ │ .set_working_memory()   │ │
│  │  NewsMixin   │ │  TraceMixin  │ │ .get_working_memory()   │ │
│  │  .news_raw() │ │  (NEW)       │ │ .log_trace()            │ │
│  │  .news_post()│ │  .log_trace()│ └──────────────────────────┘ │
│  └──────────────┘ └──────────────┘                              │
└─────────────────────────────────────────────────────────────────┘
                            │
                     Brain gRPC / Local
                            │
                    ┌───────┴────────┐
                    │   Postgres     │
                    │   + Redis      │
                    └────────────────┘
```

**Key isolation rules:**
- Each graph reads/writes only its domain tables
- All data is scoped by `tenant_id` (mandatory on every call)
- Episodes and facts are additionally scoped by `user_id`
- Admin service can read across tenants (with admin token)
- Redis keys are namespaced: `{layer}:{tenant_id}:{scope}:{key}`

---

## 4. Memory Tools for Auto-Discovery

Brain exposes LangChain `@tool`-decorated functions that agents pick up via `discover_all_tools()`:

```python
# contextrouter/modules/tools/brain_memory_tools.py

@tool
async def remember_fact(
    user_id: str,
    key: str,
    value: str,
    tenant_id: str = "default",
    confidence: float = 0.9,
) -> str:
    """Store a persistent fact about the user in Brain's Entity Memory.

    Use this when the user explicitly states a preference, constraint, or
    personal detail worth remembering across sessions.

    Examples:
    - User prefers Ukrainian language → remember_fact("u1", "language", "uk")
    - User is allergic to penicillin → remember_fact("u1", "allergy", "penicillin")

    Args:
        user_id: User identifier.
        key: Fact key (e.g., "language", "preferred_color").
        value: Fact value.
        tenant_id: Tenant scope.
        confidence: How certain (0-1).

    Returns:
        Confirmation message.
    """
    brain = _get_brain_client()
    await brain.upsert_fact(
        tenant_id=tenant_id,
        user_id=user_id,
        key=key,
        value=value,
        confidence=confidence,
    )
    return f"Remembered: {key}={value} for user {user_id}"


@tool
async def recall_facts(
    user_id: str,
    tenant_id: str = "default",
) -> str:
    """Retrieve all known facts about a user from Brain's Entity Memory.

    Use this at the beginning of a conversation to personalize responses,
    or when you need to recall user preferences/constraints.

    Args:
        user_id: User identifier.
        tenant_id: Tenant scope.

    Returns:
        JSON dict of known facts, or empty dict if none.
    """
    brain = _get_brain_client()
    facts = await brain.get_user_facts(tenant_id=tenant_id, user_id=user_id)
    return json.dumps(facts, ensure_ascii=False)


@tool
async def save_conversation_note(
    user_id: str,
    session_id: str,
    note: str,
    tenant_id: str = "default",
) -> str:
    """Save a conversation summary to Brain's Episodic Memory.

    Use this at the end of a meaningful interaction to preserve context
    for future sessions. The note should be a concise summary of what
    was discussed and decided.

    Args:
        user_id: User identifier.
        session_id: Current session.
        note: Summary of the interaction.
        tenant_id: Tenant scope.

    Returns:
        Confirmation message.
    """
    brain = _get_brain_client()
    await brain.add_episode(
        tenant_id=tenant_id,
        user_id=user_id,
        session_id=session_id,
        content=note,
    )
    return f"Saved conversation note for user {user_id}"


@tool
async def recall_history(
    user_id: str,
    tenant_id: str = "default",
    limit: int = 5,
) -> str:
    """Recall recent conversation history from Brain's Episodic Memory.

    Use this to understand what happened in previous sessions with this user.

    Args:
        user_id: User identifier.
        tenant_id: Tenant scope.
        limit: Number of recent episodes (default: 5).

    Returns:
        JSON list of recent episodes with timestamps.
    """
    brain = _get_brain_client()
    episodes = await brain.get_recent_episodes(
        tenant_id=tenant_id, user_id=user_id, limit=limit,
    )
    return json.dumps(episodes, ensure_ascii=False, default=str)
```

These tools are:
- **Domain-agnostic** — work for any graph (RAG, Commerce, PinkPony)
- **Discovered automatically** by `discover_all_tools()`
- **Tenant-isolated** — every call requires `tenant_id`
- **Traceable** — `trace_id` propagated through ContextUnit

---

## 5. DB Schema / Migrations

### 5.1 New Table: `agent_traces`

Added to `_core_schema()` in Brain's `schema.py`:

```sql
-- Agent Traces (interaction log for admin visibility)
CREATE TABLE IF NOT EXISTS agent_traces (
    id              UUID PRIMARY KEY,
    tenant_id       TEXT NOT NULL,
    user_id         TEXT NULL,
    session_id      TEXT NULL,
    graph_name      TEXT NOT NULL,
    agent_name      TEXT NULL,
    input_summary   TEXT NULL,
    output_summary  TEXT NULL,
    tool_calls      JSONB DEFAULT '[]'::jsonb,
    token_usage     JSONB DEFAULT '{}'::jsonb,
    duration_ms     INTEGER NULL,
    status          TEXT NOT NULL DEFAULT 'running',
    error_message   TEXT NULL,
    metadata        JSONB DEFAULT '{}'::jsonb,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at    TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS agent_traces_tenant_idx ON agent_traces (tenant_id);
CREATE INDEX IF NOT EXISTS agent_traces_user_idx ON agent_traces (user_id);
CREATE INDEX IF NOT EXISTS agent_traces_session_idx ON agent_traces (session_id);
CREATE INDEX IF NOT EXISTS agent_traces_started_idx ON agent_traces (started_at DESC);
CREATE INDEX IF NOT EXISTS agent_traces_graph_idx ON agent_traces (graph_name);
CREATE INDEX IF NOT EXISTS agent_traces_status_idx ON agent_traces (status);
```

### 5.2 Migration Strategy

Brain uses Alembic migrations (`services/contextbrain/migrations/`).
New migration: `0007_agent_traces.py`

```python
def upgrade():
    op.execute("""
        CREATE TABLE IF NOT EXISTS agent_traces (
            id UUID PRIMARY KEY, ...
        );
        -- indexes
    """)

def downgrade():
    op.execute("DROP TABLE IF EXISTS agent_traces;")
```

### 5.3 Existing Tables (Already Created — No Migration Needed)

| Table | Created In | Status |
|-------|-----------|--------|
| `episodic_events` | `_core_schema()` | ✅ Schema exists, storage works, **SDK gap** |
| `user_facts` | `_core_schema()` | ⚠️ Schema exists, **missing `tenant_id`** (see 5.4) |
| `knowledge_nodes` | `_core_schema()` | ✅ Fully working |
| `knowledge_edges` | `_core_schema()` | ✅ Fully working |

### 5.4 Schema Fix: `user_facts.tenant_id` (Migration 0007b)

**Problem**: The `user_facts` table was created without `tenant_id`. The PK is `(user_id, fact_key)`.
If two tenants share the same user_id format, facts collide silently.

**Fix** (Alembic migration):

```sql
-- Add tenant_id column with default for existing rows
ALTER TABLE user_facts ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';

-- Drop old PK and recreate with tenant isolation
ALTER TABLE user_facts DROP CONSTRAINT IF EXISTS user_facts_pkey;
ALTER TABLE user_facts ADD PRIMARY KEY (tenant_id, user_id, fact_key);

-- Update index
DROP INDEX IF EXISTS user_facts_user_idx;
CREATE INDEX IF NOT EXISTS user_facts_tenant_user_idx ON user_facts (tenant_id, user_id);
```

**Brain storage update**: `upsert_fact()` in `episodes.py` must accept and use `tenant_id`.

### 5.5 Missing Table: `tool_skills` (Procedural Memory — Migration 0007c)

The original 5-layer plan specified a `tool_skills` table for semantic tool discovery.
Currently tools are indexed via `brain.upsert(source_type="procedural")` into `knowledge_nodes`,
which works but mixes tool metadata with document content.

**Decision**: Use `knowledge_nodes` with `source_type = 'procedural'` for now (already works).
Defer a dedicated `tool_skills` table until semantic tool selection is proven useful in production.

If needed later:

```sql
CREATE TABLE IF NOT EXISTS tool_skills (
    tool_name       TEXT PRIMARY KEY,
    description     TEXT NOT NULL,
    schema          JSONB NOT NULL DEFAULT '{}',
    embedding       VECTOR(%d) NULL,
    metadata        JSONB NOT NULL DEFAULT '{}',
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS tool_skills_embedding_hnsw
  ON tool_skills USING hnsw (embedding vector_cosine_ops);
```

### 5.6 Retention & Distillation (Background Job)

From the original plan (`high_unified_memory_architecture.md`):
- **Episodic retention**: 30 days
- **Fact distillation**: After 30 days, a background agent summarizes episodes into Entity Memory facts, then deletes old episodes

This is implemented as a **Worker schedule** (ContextWorker / Temporal):

```python
# Worker job: episodic_retention
# Schedule: daily at 03:00 UTC
# Steps:
#   1. SELECT episodes WHERE created_at < now() - interval '30 days'
#   2. For each batch: LLM summarize → extract facts → brain.upsert_fact()
#   3. DELETE processed episodes
#   4. Log trace with distillation stats
```

**Phase**: Deferred to Phase 5 (after core memory works end-to-end).
Requires ContextWorker integration + LLM access for summarization.

---

## 6. New Proto RPCs

Add to `brain.proto` (backward compatible — new RPCs only):

```protobuf
// =========================================
// Episodic & Entity Memory (reads)
// =========================================

// Get recent episodes for a user
// Request payload: {tenant_id, user_id, limit?}
// Response payload: {id, content, metadata, created_at}
rpc GetRecentEpisodes(contextcore.ContextUnit) returns (stream contextcore.ContextUnit);

// Get all facts for a user
// Request payload: {tenant_id, user_id}
// Response payload: {fact_key, fact_value, confidence, updated_at}
rpc GetUserFacts(contextcore.ContextUnit) returns (stream contextcore.ContextUnit);

// =========================================
// Working Memory (Redis-backed)
// =========================================

// Set working memory entry
// Request payload: {tenant_id, session_id, key, value, ttl_seconds?}
rpc SetWorkingMemory(contextcore.ContextUnit) returns (contextcore.ContextUnit);

// Get working memory entry
// Request payload: {tenant_id, session_id, key}
// Response payload: {value}
rpc GetWorkingMemory(contextcore.ContextUnit) returns (contextcore.ContextUnit);

// =========================================
// Agent Traces
// =========================================

// Log agent trace (start or update)
// Request payload: {tenant_id, graph_name, agent_name?, input_summary?, ...}
rpc LogTrace(contextcore.ContextUnit) returns (contextcore.ContextUnit);

// Get agent traces (for admin)
// Request payload: {tenant_id, user_id?, session_id?, limit?, since?}
rpc GetTraces(contextcore.ContextUnit) returns (stream contextcore.ContextUnit);
```

---

## 7. BrainClient SDK — New MemoryMixin

```python
# contextcore/sdk/brain/memory.py

class MemoryMixin:
    """Mixin for episodic, entity, and working memory operations."""

    async def add_episode(
        self: BrainClientBase,
        *,
        tenant_id: str,
        user_id: str,
        content: str,
        session_id: str | None = None,
        metadata: dict | None = None,
    ) -> str: ...

    async def get_recent_episodes(
        self: BrainClientBase,
        *,
        tenant_id: str,
        user_id: str,
        limit: int = 5,
    ) -> list[dict]: ...

    async def upsert_fact(
        self: BrainClientBase,
        *,
        tenant_id: str,
        user_id: str,
        key: str,
        value: Any,
        confidence: float = 1.0,
    ) -> None: ...

    async def get_user_facts(
        self: BrainClientBase,
        *,
        tenant_id: str,
        user_id: str,
    ) -> dict[str, Any]: ...

    async def set_working_memory(
        self: BrainClientBase,
        *,
        tenant_id: str,
        session_id: str,
        key: str,
        value: Any,
        ttl_seconds: int = 3600,
    ) -> None: ...

    async def get_working_memory(
        self: BrainClientBase,
        *,
        tenant_id: str,
        session_id: str,
        key: str,
    ) -> Any | None: ...
```

Update `BrainClient` composition:
```python
class BrainClient(KnowledgeMixin, NewsMixin, CommerceMixin, MemoryMixin, TraceMixin, BrainClientBase):
    ...
```

---

## 8. Redis Architecture (Revised Feb 2026)

### Decision: Redis Stays in Router

After architectural review, Redis is **not** migrating from Router to Brain.
Redis in Router serves **compute state** concerns, not storage:

| Use Case | Service | Rationale |
|----------|---------|-----------|
| **LangGraph Checkpoints** | Router ⚡ | Compute state — graph execution continuity |
| **Rate Limiting** | Router ⚡ | Gateway concern — API edge protection |
| **Settings/Session/Query Cache** | Router ⚡ | Local performance — InMemoryCache + Redis backing |
| **Persistent Agent Memory** | Brain 🧠 | Storage — user facts, episodes, working memory |

**Rule**: Redis in Router = operational compute state (like RAM for CPU).
Brain owns persistent memory via gRPC RPCs, not direct Redis.

### Router Redis Keys (unchanged, Router-owned)

```
# LangGraph Checkpoints (Router compute state)
checkpoint:dispatcher:{thread_id}                TTL: 24hr

# Rate Limiting (Router gateway)
rl:{identifier}                                   TTL: window_seconds

# Cache (Router performance)
query:{tenant_id}:{hash}                          TTL: configurable
session:{tenant_id}:{session_id}                  TTL: configurable
settings:{tenant_id}:{name}                       TTL: configurable
```

### Brain Working Memory Keys (Brain-owned, via gRPC)

```
# Working Memory (persistent hot state per session)
wm:{tenant_id}:{session_id}:{key}               TTL: 1hr (configurable)

# LangGraph Checkpoints (Brain-managed, future)
lg:{tenant_id}:{thread_id}:checkpoint            TTL: 24hr
lg:{tenant_id}:{thread_id}:messages              TTL: 24hr
```

### Migration: Agent Memory Tools Only

The only migration is Router's `redis_memory.py` tools → Brain SDK:

| Before (deprecated) | After |
|---------------------|-------|
| `store_memory()` tool → direct Router Redis | `BrainClient.set_working_memory()` → Brain gRPC → Brain Redis |
| `retrieve_memory()` tool → direct Router Redis | `BrainClient.get_working_memory()` → Brain gRPC → Brain Redis |

Router's `RedisProvider`, `RedisCheckpointSaver`, `RateLimiter`, and `InMemoryCache`
remain in Router — they are compute concerns, not storage.

---

## 9. Admin Integration

Admin service (ContextView) gets these capabilities:

```python
# What admin can query via gRPC:

# 1. Agent Traces — "What did agents do?"
traces = brain.get_traces(tenant_id="nszu", limit=50, since="2026-02-01")
# → [{graph: "rag_retrieval", agent: "dispatcher", duration: 1200ms, tool_calls: [...]}]

# 2. Episodic Memory — "What does the system remember?"
episodes = brain.get_recent_episodes(tenant_id="nszu", user_id="dr_ivanov", limit=20)
# → [{content: "User asked about drug interactions...", created_at: "..."}]

# 3. Entity Memory — "What does the system know about this user?"
facts = brain.get_user_facts(tenant_id="nszu", user_id="dr_ivanov")
# → {language: "uk", specialty: "cardiology", preferred_format: "tables"}

# 4. Working Memory — "What's in hot state right now?"
session = brain.get_working_memory(tenant_id="nszu", session_id="s123", key="*")
# → {last_query: "...", cached_results: [...]}
```

Cross-reference with Langfuse:
```
agent_traces.id (UUID) == langfuse trace_id
→ Admin clicks trace → opens Langfuse with full LLM-level detail
```

---

## 10. Implementation Order

### Phase 1: SDK Gap Fix + Schema Fix (Day 1)
- [ ] Migration `0007a`: Add `agent_traces` table
- [ ] Migration `0007b`: Add `tenant_id` to `user_facts`, fix PK
- [ ] Create `contextcore/sdk/brain/memory.py` with `MemoryMixin`
- [ ] Add `add_episode()`, `get_recent_episodes()`, `upsert_fact()`, `get_user_facts()` (gRPC + local)
- [ ] Update `BrainClient` class to include `MemoryMixin`
- [ ] Add `GetRecentEpisodes` and `GetUserFacts` RPCs to `brain.proto`
- [ ] Compile protos, update exports
- [ ] Add Brain handlers for new RPCs
- [ ] Update Brain storage `upsert_fact()` to require `tenant_id`
- [ ] Fix `MemoryManager.compile_context()` — replace placeholders with real data
- [ ] Tests for all new SDK methods

### Phase 2: Memory Tools + Traces (Day 2)
- [ ] Create `contextrouter/modules/tools/brain_memory_tools.py`
- [ ] Four tools: `remember_fact`, `recall_facts`, `save_conversation_note`, `recall_history`
- [ ] Auto-register in `discover_all_tools()`
- [ ] Create `contextcore/sdk/brain/traces.py` with `TraceMixin`
- [ ] Add `LogTrace` and `GetTraces` RPCs
- [ ] Wire trace logging into chat runners

### Phase 3: Agent Memory Tools → Brain SDK (Day 3)
- [ ] Add Redis connection to Brain service (`BRAIN_REDIS_URL`) ✅ Done
- [ ] Implement `SetWorkingMemory`/`GetWorkingMemory` RPCs ✅ Done
- [ ] Create `brain_memory_tools.py` in Router that calls BrainClient SDK
- [ ] Deprecate `redis_memory.py` tools in Router ✅ Done
- [ ] Remove `store_memory`/`retrieve_memory` direct Redis calls
- [ ] Router Redis stays for: checkpoints, rate-limiting, cache (see Section 8)

### Phase 4: Admin Visibility (Day 4)
- [ ] Wire `GetTraces` into AdminService
- [ ] Wire `GetRecentEpisodes` / `GetUserFacts` into AdminService
- [ ] Add Langfuse trace_id cross-reference
- [ ] Admin UI component (ContextView) for trace viewer

### Phase 5: Retention & Distillation (Future)
- [ ] ContextWorker schedule: daily episodic cleanup (30-day window)
- [ ] LLM-based fact distillation from old episodes
- [ ] Semantic cache warm-up from distilled facts
- [ ] Monitoring: track memory growth per tenant

---

## 11. Answers to Architecture Questions

### Q: Чому Redis не частина Brain?
**A**: Історично Redis був доданий в Router як швидкий хак для кешування запитів. Це помилка — Redis є storage layer, а будь-яке сховище належить Brain. План переносу: Phase 3 вище. Brain стає єдиним gateway до всього persistent + ephemeral state.

### Q: Де зберігаються трейси?
**A**: Зараз — **тільки Langfuse Cloud** (зовнішній SaaS). Локально — ніде. Рішення: таблиця `agent_traces` в Brain Postgres + cross-reference через спільний `trace_id`. Langfuse зберігає LLM-level деталі (токени, промпти), Brain зберігає structured log (який граф, які тулзи, скільки тривав, результат).

### Q: Як агенти працюють з пам'яттю без прив'язки до конкретного графа?
**A**: Через `brain_memory_tools.py` — 4 LangChain @tool функції, які піднімаються через `discover_all_tools()`. Будь-який граф (RAG, Commerce, PinkPony, Dispatcher) автоматично отримує `remember_fact`, `recall_facts`, `save_conversation_note`, `recall_history`. Дані зберігаються в Brain Postgres, ізольовані по `tenant_id` + `user_id`.

### Q: Як розділяються дані між графами?
**A**: Через Postgres schemas і tenant scoping:
- **core schema**: `episodic_events`, `user_facts`, `agent_traces`, `knowledge_nodes` — спільні для всіх графів
- **commerce schema**: `catalog_taxonomy`, dealer products — тільки Commerce граф
- **news_engine schema**: `news_raw`, `news_facts`, `news_posts` — тільки PinkPony граф
- Кожен виклик в BrainClient вимагає `tenant_id` — дані одного тенанта невидимі іншому

### Q: Чи потрібні вшиті міграції?
**A**: Так, Alembic міграція `0007_agent_traces.py` для нової таблиці. Для `episodic_events` і `user_facts` — міграції вже існують в core schema, таблиці вже створюються при першому запуску Brain.

---

## 12. Definition of Done

- [ ] `brain.add_episode()` SDK method works in gRPC and local mode
- [ ] `brain.get_recent_episodes()` returns real data
- [ ] `brain.upsert_fact()` persists to `user_facts`
- [ ] `brain.get_user_facts()` returns real data
- [ ] `MemoryManager.compile_context()` includes real episodic + entity data
- [ ] `brain_memory_tools.py` tools appear in `discover_all_tools()` output
- [ ] `agent_traces` migration applied
- [ ] At least 1 graph (RAG) produces traces + episodes end-to-end
- [ ] Admin can read traces and memory via gRPC
- [ ] All existing tests pass
