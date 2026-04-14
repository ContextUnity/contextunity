# Flat Memory Architecture — ContextBrain as Shared Cognitive Space

**Status**: 🚧 In Progress (Phase A blackboard infra done)
**Priority**: High
**Blast Radius**: High (Brain, Router, Worker, Core)
**Date**: 2026-04-13

**Related Plans:**
- [Adaptive Agent Memory](./high_adaptive_agent_memory.md) — Phase 1-3 implementation details (Letta/Mem0/Hindsight patterns). Becomes a sub-component of this architecture.
- [DuckDB Analytical Engine](./duckdb_analytical_engine.md) — OLAP layer for cold memory analytics
- [Router: Unified Graph Compiler](../router/high_graph_compiler.md) — Graph nodes that consume and produce memory references
- [Router: Autonomous Graph Generation](../router/high_autonomous_graph_generation.md) — Phase 7 agents that reason against shared memory
- [Security Mitigation](../router/high_security_mitigation.md) — Token-based memory scoping
- [Router: Autonomous Model Distillation](../router/high_autonomous_model_distillation.md) — Q-values from `agent_experiences` as training signal for LoRA fine-tuning
- [Graceful Degradation](../_platform/high_graceful_degradation.md) — Local Brain MCP for dev agents, SQLite-vec storage backend, In-Process Mesh

---

## 1. Vision

Traditional agent architecture treats memory as a **tool** — agents explicitly call `recall_facts()` or `search_memory()`. This forces every agent to know when, what, and how to remember. Most don't.

Flat Memory inverts this: memory becomes the **medium** in which agents operate. Instead of passing data blobs through gRPC, agents read from and write to a shared PostgreSQL-based knowledge space. `ContextUnit` becomes a **reference envelope** — carrying UUIDs to records that sit immovably in Brain, not copies of data that bloat every hop.

### End State

```
┌─────────────────────────────────────────────────────────────────────┐
│                     Flat Memory (ContextBrain PostgreSQL)            │
│                                                                     │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌────────────┐ │
│  │ Knowledge    │ │ Experiences  │ │ Entity       │ │ Plans &    │ │
│  │ Nodes        │ │ (Episodes +  │ │ Memory       │ │ Q-Values   │ │
│  │ (vectors,    │ │  Q-values)   │ │ (User Facts, │ │ (intent    │ │
│  │  KG, ltree)  │ │              │ │  Peer Models)│ │  weights)  │ │
│  └──────┬───────┘ └──────┬───────┘ └──────┬───────┘ └─────┬──────┘ │
│         │                │                │               │        │
│         └────────────────┴────────────────┴───────────────┘        │
│                         Unified Query Layer                         │
│                    (spatial + semantic + temporal)                   │
│     ┌──────────────────────────────────────────────────────────┐    │
│     │  RLS: tenant_id + user_id from ContextToken → PG session  │    │
│     └──────────────────────────────────────────────────────────┘    │
└────────────────────────────┬────────────────────────────────────────┘
                             │ gRPC (ContextUnit with UUID refs)
        ┌────────────────────┼────────────────────┐
        ▼                    ▼                    ▼
  ContextRouter        ContextWorker         Consumer Project
  (graph execution,    (Sleep/Distill,       (federated tools,
   LLM calls,          Q-value updates,      domain data via
   memory injection)   synthesis)            BiDi)
```

---

## 2. Infrastructure Mapping

### What already exists ✅

| Concept | Current Infrastructure | Status |
|:--------|:---------------------|:-------|
| **Vector storage** | `knowledge_nodes` + pgvector HNSW index | ✅ Production |
| **Knowledge Graph** | `knowledge_edges` + `knowledge_aliases` | ✅ Production |
| **Episodic memory** | `episodic_events` (UUID PK, embedding) | ✅ Production |
| **Entity memory** | `user_facts` (key/value, confidence, source_id) | ✅ Production |
| **Spatial paths** | `taxonomy_path LTREE` on `knowledge_nodes` + GIST index | ✅ Production |
| **Taxonomy hierarchy** | `catalog_taxonomy` with `LTREE` paths | ✅ Production |
| **Tenant isolation (app-level)** | `tenant_id` column on all tables + WHERE filters | ✅ Production |
| **RLS policies** | `_rls_policies()` — per-table ROW LEVEL SECURITY on tenant_id + user_id | ✅ Defined, needs activation |
| **Full-text search** | `search_vector TSVECTOR` + GIN index on `knowledge_nodes` | ✅ Production |
| **Hybrid search** | pgvector cosine + tsvector BM25 + taxonomy scope | ✅ Production |
| **DuckDB OLAP** | `MatchDuckDB` RPC + analytical engine plan | ✅ Proto exists |
| **Distillation (basic)** | `retention.py` in Worker — simple fact extraction | ✅ Basic |
| **LLM distillation** | `high_adaptive_agent_memory.md` Phase 2 — full plan | 📋 Planned |
| **Auto-extract** | `high_adaptive_agent_memory.md` Phase 3 — Mem0 pattern | 📋 Planned |
| **Core memory injection** | `high_adaptive_agent_memory.md` Phase 1 — Letta pattern | 📋 Planned |
| **Agent traces** | `agent_traces` table + `LogTrace`/`GetTraces` RPCs | ✅ Production |
| **Execution provenance** | `provenance TEXT[]` column on `agent_traces` | ✅ Production |

### What needs to be built 🔧

| Concept | Source | What's missing |
|:--------|:-------|:-------------|
| **Pass-by-Reference** | Core idea | ContextUnit payload carrying UUID refs instead of data blobs |
| **Blackboard read/write** | Core idea | Unified write/read RPCs for blackboard pattern |
| **Q-values / experience weights** | OpenExp | New columns or table for outcome-based reward scoring |
| **Spatial filtering (Wing/Room)** | MemPalace | Formalizing ltree paths as Wing.Room hierarchy for memory |
| **Semantic synthesis ("Sleep")** | SimpleMem + Honcho | Worker workflow that compresses, synthesizes, resolves conflicts |
| **Peer dynamics** | Honcho | Agent-about-agent fact modeling (theory of mind) |
| **Context Seeds** | TrustGraph | Portable knowledge packages with versioning |
| **Intent-aware retrieval** | SimpleMem | Query planner that determines search depth/scope |
| **Compiled graph memory injection** | Graph Compiler gap | `pipeline: memory: true` translates to actual nodes |

---

## 3. Architectural Components

### 3.1 Pass-by-Reference Protocol

Current ContextUnit carries full payload data through gRPC:
```
Agent A → Router → Agent B: ContextUnit { payload: { huge_text: "..." } }
```

Flat Memory pattern: ContextUnit carries UUID references:
```
Agent A writes to Brain → gets UUID
Agent A → Router → Agent B: ContextUnit { payload: { memory_ref: "uuid-123" } }
Agent B reads from Brain by UUID → gets full data
```

**Infrastructure impact**: Minimal. ContextUnit payload is already `dict[str, Any]`. Convention, not schema change.

**I/O Load Profile**: For simple graphs with `pipeline: memory: true`, Brain receives ~2 gRPC calls (memory_load + memory_save). However, complex autonomous DAGs can generate **significantly higher load**: a Meta-Planner spawning 10 sub-agents, each with `experience_lookup: true`, produces 10+ `QueryExperiences` calls; a Commerce batch enriching 50 products writes 50 blackboard records. The architecture must handle this gracefully via:
- **PgBouncer** in transaction pooling mode (already in production for Brain)
- **Batched RPCs**: `ReadBlackboard` accepts `ids: [UUID, ...]` — always batch, never N+1
- **Session-level cache**: Router maintains a per-graph-run in-memory cache of resolved UUIDs (same record is never fetched twice within one graph execution)
- **Write coalescing**: Multiple small blackboard writes within the same node can be buffered and flushed as a single batch INSERT

**New Brain RPCs**:
```protobuf
// Write arbitrary data to the blackboard, return UUID
// Request payload: {tenant_id, scope_path: "medical.analysis.report_123",
//                   content, metadata?, ttl_seconds?}
// Response payload: {id: UUID, scope_path, created_at}
rpc WriteBlackboard(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);

// Read one or more records by UUID(s) — STRICTLY BATCHED, never single-id
// Request payload: {ids: [UUID, ...]}
// Response payload: {records: [{id, content, metadata, scope_path}]}
rpc ReadBlackboard(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
```

**PostgreSQL**: New `blackboard_records` table:
```sql
CREATE UNLOGGED TABLE IF NOT EXISTS blackboard_records (
    -- UNLOGGED: no WAL overhead (2-3x faster writes). Acceptable because
    -- blackboard is ephemeral scratch data — loss on PostgreSQL crash is OK,
    -- the graph will re-execute. Trade-off: not replicated to standby.
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   TEXT NOT NULL,
    scope_path  LTREE NOT NULL,           -- spatial: "tenant.project.session.step"
    content     JSONB NOT NULL,
    embedding   VECTOR(dim) NULL,         -- optional semantic index
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    ttl_until   TIMESTAMPTZ NULL,         -- auto-expire scratch data
    created_by  TEXT NULL,                -- agent_id / node_name
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX blackboard_scope_gist ON blackboard_records USING GIST (scope_path);
CREATE INDEX blackboard_tenant_idx ON blackboard_records (tenant_id);
CREATE INDEX blackboard_ttl_idx ON blackboard_records (ttl_until) WHERE ttl_until IS NOT NULL;
```

**Key design**: `scope_path` uses ltree for spatial filtering (see §3.3). TTL enables automatic cleanup of ephemeral graph state — non-durable scratch data auto-expires. Table is `UNLOGGED` to minimize I/O overhead from high-frequency writes (no WAL). Trade-off: data lost on PostgreSQL crash (acceptable for scratch data) and not replicated to standby replicas.

### 3.2 Experience Memory & Q-Values (OpenExp Pattern)

Each experience record (an agent's action + outcome) carries a Q-value that indicates historical success. Subsequent agents consult these when choosing plans.

**New table**: `agent_experiences`
```sql
CREATE TABLE IF NOT EXISTS agent_experiences (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       TEXT NOT NULL,
    agent_id        TEXT NOT NULL,
    graph_name      TEXT NULL,
    graph_run_id    UUID NULL,              -- links all experiences from one graph execution
    
    -- What was done
    action_type     TEXT NOT NULL,         -- "plan", "tool_call", "llm_prompt", ...
    action_data     JSONB NOT NULL,        -- the action itself
    context_summary TEXT NULL,             -- compressed context that led to this action
    client_id       TEXT NULL,             -- for pipeline outcome resolution (e.g., product_id, patient_id)
    
    -- Node classification (for credit assignment)
    node_role       TEXT NOT NULL DEFAULT 'worker'
                    CHECK (node_role IN ('planner','worker','terminal','router')),
    fault_class     TEXT NULL
                    CHECK (fault_class IN ('agent_fault','infra_fault','upstream_fault')),
    
    -- Lifecycle (OpenExp 8-state pattern)
    status          TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active','confirmed','outdated',
                                      'archived','contradicted','superseded','merged','deleted')),
    
    -- Outcome assessment (3-layer from OpenExp)
    q_action        DOUBLE PRECISION NOT NULL DEFAULT 0.5,  -- did the action succeed?
    q_hypothesis    DOUBLE PRECISION NOT NULL DEFAULT 0.5,  -- was the reasoning correct?
    q_relevance     DOUBLE PRECISION NOT NULL DEFAULT 0.5,  -- was context appropriate?
    q_composite     DOUBLE PRECISION GENERATED ALWAYS AS (
                        (q_action * 0.5) + (q_hypothesis * 0.3) + (q_relevance * 0.2)
                    ) STORED,
    
    -- Spatial + temporal
    scope_path      LTREE NULL,
    embedding       VECTOR(dim) NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX experiences_q_composite_idx ON agent_experiences (q_composite DESC);
CREATE INDEX experiences_scope_gist ON agent_experiences USING GIST (scope_path);
CREATE INDEX experiences_agent_idx ON agent_experiences (agent_id);
CREATE INDEX experiences_run_idx ON agent_experiences (graph_run_id);
CREATE INDEX experiences_status_idx ON agent_experiences (status) WHERE status IN ('active', 'confirmed');
```

**Partitioning**: `agent_experiences` grows unboundedly (each graph run produces N records). Use monthly range partitioning on `created_at` to enable instant `DROP PARTITION` for old data instead of vacuum-intensive DELETE:
```sql
-- Convert to partitioned table during initial creation:
CREATE TABLE agent_experiences (...) PARTITION BY RANGE (created_at);
CREATE TABLE agent_experiences_2026_04 PARTITION OF agent_experiences
    FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');
-- pg_partman or Worker schedule auto-creates future partitions
```
Retention policy: configurable per-tenant, default 6 months. Expired partitions are detached and dropped.

**Lifecycle weights** (applied during QueryExperiences scoring):
```
confirmed = 1.2×    active = 1.0×    outdated = 0.5×    archived = 0.3×
```

**Epsilon-greedy exploration**: 10% of queries surface one experience below the Q threshold. This prevents premature convergence and allows recovery from incorrect initial assessments.
```
exploration_rate = 0.1  (configurable per-manifest)
if random() < exploration_rate:
    inject 1 experience with q_composite < min_q threshold
```

**New Brain RPCs**:
```protobuf
// Record an agent experience with outcome
rpc RecordExperience(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);

// Query similar past experiences, ranked by Q-value
// Request: {tenant_id, context_embedding, action_type?, min_q?: 0.6, limit: 5, exploration_rate?: 0.1}
// Response: {experiences: [{action_data, q_composite, context_summary, status}]}
rpc QueryExperiences(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);

// Update Q-values after outcome is known
// Request: {experience_id, q_action, q_hypothesis, q_relevance}
rpc UpdateExperienceQ(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
```

#### Fault Classification

Not all failures are equal. Before any Q-value update, the system classifies the failure cause:

| Fault Class | Meaning | Q-value Impact | Example |
|:------------|:--------|:---------------|:--------|
| `agent_fault` | The node's logic or LLM output caused the failure | Full penalty to the responsible node | LLM hallucination, wrong tool arguments, invalid output format |
| `infra_fault` | Infrastructure failure unrelated to agent logic | **No Q-value change** — experience discarded or marked `status='archived'` | Network timeout, OOM, database connection lost, rate limit hit |
| `upstream_fault` | An external system (BiDi host, 3rd-party API) failed | **No penalty to agent** — optional `q_relevance` note that this tool/host is unreliable | BiDi tool executor unreachable, external API 5xx |

Classification is performed by the graph compiler's error handler, which inspects the exception type (e.g., `TimeoutError` → `infra_fault`, `ValidationError` → `agent_fault`, `grpc.StatusCode.UNAVAILABLE` → `upstream_fault`). Only `agent_fault` triggers Q-value penalties.

#### Node Roles & Scoped Attribution

Each experience carries a `node_role` that determines how rewards and penalties are scoped:

| Role | Description | Q-value Rules |
|:-----|:-----------|:--------------|
| `worker` | Deterministic or LLM node that performs a bounded task (parser, embedder, enricher) | `q_action` updated **locally only** — success/failure of *this node's execution* |
| `planner` | LLM node that selects strategies, chooses paths, or generates plans | `q_hypothesis` updated when the *chosen path* succeeds or fails downstream |
| `terminal` | The final node that produces the user-facing output | `q_action` updated based on **pipeline outcome** (downstream business signals, user feedback) |
| `router` | Conditional routing function that selects graph branches | `q_hypothesis` updated when the *selected branch* leads to success or failure |

#### Reward Signals — Four Sources (OpenExp Pattern)

Q-values are updated from four complementary signal sources. Each source targets specific Q-dimensions and respects node roles:

| Source | What it measures | Which Q? | Scope | Latency |
|:-------|:----------------|:---------|:------|:--------|
| **Node execution** | Did this specific node complete without `agent_fault`? | `q_action` | **Local** — only the executing node | Real-time |
| **Session outcome** | Did the user continue the conversation / accept the output? | `q_relevance` | **Global** — all nodes in the graph run, with **positional discount** (terminal node gets full weight, earlier nodes get diminishing weight) | Real-time |
| **Explicit review** | Admin verdict in View dashboard: verified / rejected / corrected | `q_action` or `q_hypothesis` depending on verdict target | **Targeted** — the specific experience under review | Async |
| **Pipeline outcome** | External business event matched to the graph run | `q_action` for `terminal` node only; `q_hypothesis` for `planner` if plan was involved | **Attributed** — see Pipeline Outcome Resolver below | Minutes–Days |

**Positional discount** for session outcome (Global relevance):
```
discount_factor = 0.7 ^ (distance_from_terminal)

Example: 5-node linear pipeline, user abandons:
  Node 5 (terminal):  q_relevance -= delta * 1.0       (full weight)
  Node 4:             q_relevance -= delta * 0.7
  Node 3:             q_relevance -= delta * 0.49
  Node 2:             q_relevance -= delta * 0.343
  Node 1 (entry):     q_relevance -= delta * 0.24       (minimal impact)
```

#### Scoped Attribution (Graph-Aware Penalty Distribution)

When a compiled graph fails, the compiler uses `agent_traces` + `graph_run_id` to distribute penalties with surgical precision:

1. **Failed node** (`fault_class = 'agent_fault'`): Receives `q_action` penalty.
2. **Planner/Router** (if exists): If a `planner` or `router` node chose the path leading to the failed node, it receives `q_hypothesis` penalty.
3. **Preceding worker nodes**: Receive **no penalty** — their `q_action` reflects their own bounded execution, which succeeded.
4. **Infra/upstream faults**: The entire graph run is marked as `inconclusive` — no Q-value updates for any node.

#### Reward Constants

All deltas are named constants, **not hardcoded values**. Defaults are provisional — to be calibrated after Phase B pilot with real traffic data.

```python
# reward_constants.py — tunable, defaults TBD after Phase B pilot

# Node execution (Local scope)
REWARD_NODE_SUCCESS       = +0.05    # node completed without error
PENALTY_AGENT_FAULT       = -0.3     # node failed due to agent logic
# No constant for infra/upstream — Q unchanged

# Session outcome (Global scope, before positional discount)
REWARD_SESSION_CONTINUED  = +0.03    # user continued conversation
PENALTY_SESSION_ABANDONED = -0.05    # user abandoned or rejected
DISCOUNT_FACTOR           =  0.7     # per-hop decay from terminal

# Planner attribution
REWARD_PATH_SUCCESS       = +0.05    # chosen path led to success
PENALTY_PATH_FAILURE      = -0.15    # chosen path led to agent_fault

# Explicit review (View dashboard) — OVERRIDE semantics, not delta.
# Admin verdict is the highest-authority signal. It SETS the Q-value
# to a fixed level, overriding any accumulated automatic signals.
# This prevents reward hacking where auto-positive signals "outvote" a rejection.
REVIEW_VERIFIED_SET_Q     =  0.9     # admin confirmed → q forced to 0.9
REVIEW_REJECTED_SET_Q     =  0.1     # admin rejected  → q forced to 0.1

# Pipeline outcome (terminal node only)
REWARD_OUTCOME_POSITIVE   = +0.1     # external business signal confirms success
PENALTY_OUTCOME_NEGATIVE  = -0.1     # external signal indicates failure

LEARNING_RATE             =  0.1     # applied to all deltas
```

Update formula:
```
q_new = clamp(q_old + delta * LEARNING_RATE, 0.0, 1.0)
```
Initial Q-values: `0.5` (neutral). Range: `[0.0, 1.0]`.

#### Pipeline Outcome Resolver

External business events are attributed to the **terminal node** of the graph run (the node that produced the final output), not to all nodes that happen to share a `client_id`. The planner (if present) receives a secondary `q_hypothesis` update.

```
Gardener enrichment graph runs for product-42:
  [parser] → [llm_enricher] → [writer (terminal)]
  All 3 experiences share graph_run_id = "run-abc"
   ↓
... hours/days later ...
Commerce reports: product-42 match_score=0.95 (high quality)
   ↓
Resolver:
  1. Find experiences WHERE graph_run_id = "run-abc"
  2. Terminal node (writer): q_action += REWARD_OUTCOME_POSITIVE
  3. Planner node (if any):  q_hypothesis += REWARD_PATH_SUCCESS
  4. Worker nodes (parser, llm_enricher): NO CHANGE
```

Resolvers are pluggable — each project registers domain-specific outcome resolvers via manifest:
```yaml
pipeline:
  memory: true
  outcome_resolvers:
    - type: "commerce_match_quality"    # queries dealer_product.confidence
    - type: "user_continuation_rate"    # default, always active
```

**Integration with Graph Compiler**: A compiled LLM node can optionally consult past experiences before generating its prompt:
```yaml
nodes:
  - name: "planner"
    type: "llm"
    config:
      experience_lookup: true        # query agent_experiences before LLM call
      experience_min_q: 0.7          # only inject experiences above this threshold
      experience_limit: 3            # max experiences in context
```

### 3.3 Spatial Filtering (MemPalace Pattern → ltree)

ltree is already active on `knowledge_nodes.taxonomy_path` and `catalog_taxonomy.path`. Flat Memory formalizes this as a navigation system for ALL memory tables.

**Hierarchy mapping**:
```
Wing (project)  →  Room (topic/domain)  →  Drawer (specific record)

ltree path: "contextmed.medical_records.patient_analysis"
            "traverse.products.normalization"
            "pinkpony.news.cybersecurity"
```

**Spatial prefix filtering** replaces expensive vector search for scoping:
```sql
-- Instead of searching ALL 500K vectors:
SELECT * FROM knowledge_nodes WHERE embedding <=> query_vec ORDER BY 1 LIMIT 10;

-- First scope by spatial position, then vector-search within scope:
SELECT * FROM knowledge_nodes 
WHERE taxonomy_path <@ 'contextmed.medical_records'::ltree  -- ltree GIST: O(log n)
  AND embedding <=> query_vec < 0.3                          -- vector search within ~5K records
ORDER BY embedding <=> query_vec LIMIT 10;
```

**Hybrid search — RRF Fusion** (gBrain/SimpleMem pattern):
```
score = Σ(1 / (k + rank_i))    where k=60 (default)

For each query:
  1. Vector search (pgvector cosine)  → ranked list
  2. Keyword search (tsvector BM25)   → ranked list
  3. [optional] Multi-query expansion → additional ranked lists
  4. RRF fusion merges all ranked lists
  5. Dedup: best chunk per source, cosine > 0.85 collapse
```

Multi-query expansion (available at `deep` and `research` tiers): LLM generates 2–3 alternative phrasings of the query. Each phrasing produces its own ranked list, all merged via RRF.

**All new tables** (`blackboard_records`, `agent_experiences`) include `scope_path LTREE` + GIST index.

**Retrieval Depth Tiers** (Honcho reasoning tiers adapted):

| Tier | Retrieval | Token Budget | When |
|:-----|:---------|:------------|:-----|
| `shallow` | Facts only (top 10) | ~50 tokens | Simple factual queries, greetings |
| `standard` | Facts + recent episodes (5) | ~200 tokens | Default for `pipeline: memory: true` |
| `deep` | Facts + episodes + Q-ranked experiences + multi-query expansion | ~500 tokens | Complex analysis, planning |
| `research` | Full history scan + pattern analysis via Router callback LLM | ~1000+ tokens | Cross-session synthesis, medical analysis |

Tier is determined by:
1. **Manifest default**: `pipeline: memory_depth: standard` (project-level)
2. **Intent analyzer output**: Graph's first LLM node classifies query complexity → overrides manifest default
3. **Node-level override**: `config: search_depth: deep` (graph-level)

**Brain-level query planner**: Agent specifies scope and depth in search request:
```yaml
# In graph node config:
config:
  brain_scope: "contextmed.medical_records"   # narrows to Wing.Room
  search_depth: "deep"                        # shallow | standard | deep | research
```

### 3.4 Semantic Synthesis — "Sleep" Workflow (SimpleMem + Honcho + gBrain)

Worker runs a Temporal workflow that:
1. **Compresses** similar episodic events into abstracted facts (SimpleMem online synthesis)
2. **Resolves conflicts** between facts (Honcho dialectical reasoning)
3. **Updates Q-values** on experiences based on downstream outcomes
4. **Prunes** expired blackboard records (`ttl_until < now()`)
5. **Generates** peer models (theory of mind — see §3.5)
6. **Extracts entities** from recent episodes (gBrain dream cycle — entity sweep)
7. **Detects staleness** — flags facts not updated in 30+ days that have related recent episodes
8. **Resolves pipeline outcomes** — matches external business signals to tagged experiences

This extends the existing `retention.py` and planned LLM distillation from `adaptive_agent_memory.md`.

**Trigger modes** (Honcho continuous dreaming adapted):

| Mode | When | Use case |
|:-----|:-----|:---------|
| `schedule` | Nightly cron (default) | Low-traffic projects (PinkPony) |
| `threshold` | Episodic count > N since last synthesis (e.g., 50) | High-traffic projects (Commerce, Med) |
| `on_demand` | MCP tool `trigger_synthesis(tenant_id, user_id)` | Admin-initiated, debugging |

```yaml
# Manifest worker section for synthesis:
worker:
  workflows:
    - workflow_type: "memory_synthesis"
      task_queue: "brain-synthesis"
      trigger: "schedule"               # or "threshold"
      trigger_threshold: 50             # episodes since last run (for threshold mode)
      router_callbacks:
        - node_type: "llm"
          model: "anthropic/claude-haiku"
          prompt_ref: "memory_synthesize"
          max_calls: 1000
          required_scope: "router:execute_node"
  schedules:
    - id: "nightly-synthesis"
      workflow_type: "memory_synthesis"
      cron: "0 3 * * *"
      timezone: "UTC"
```

**Synthesis phases**:
```
Sleep Workflow (Worker)
  │
  ├── 1. Compress episodes → facts
  │      GetRecentEpisodes → LLM extract (Router callback) → UpsertFact
  │
  ├── 2. PII scan before storage
  │      All new/updated facts → Zero.ScanPII() → redact or reject
  │
  ├── 3. Resolve conflicts
  │      Find contradictory facts → LLM arbitrate → UpsertFact (winner)
  │      Loser marked status='contradicted' with pointer to winner
  │
  ├── 4. Update Q-values (batch)
  │      Implicit signals + View review verdicts + pipeline outcomes → compute reward → UpdateExperienceQ
  │
  ├── 5. Prune blackboard
  │      DELETE FROM blackboard_records WHERE ttl_until < now()
  │
  ├── 6. Generate peer models
  │      Analyze interaction patterns → UpsertFact(user/agent peer model)
  │
  ├── 7. Entity extraction (gBrain dream cycle)
  │      Scan recent episodes → LLM detect new entities (people, projects, concepts)
  │      → UpsertFact with source_id='synthesis', status='active'
  │
  ├── 8. Staleness detection
  │      Find facts where updated_at < now() - 30d AND related recent episodes exist
  │      → Mark status='outdated', surface in View dashboard
  │
  └── 9. Pipeline outcome resolution
        Match pending outcome signals to tagged experiences → reward
```

### 3.5 Peer Dynamics (Honcho Pattern)

Agents build "theory of mind" — models of users and other agents. These live in `user_facts` with a special `fact_key` namespace:

```
user_facts:
  (tenant, user_123, "preferred_language")    → "uk"            # user preference
  (tenant, user_123, "communication_style")   → "concise"       # user behavior model
  (tenant, agent:planner, "success_rate")     → 0.82            # agent self-model
  (tenant, agent:planner, "peer:verifier")    → "strict, often rejects first draft"  # agent-about-agent
```

No new tables needed — `user_facts` with `user_id = "agent:<agent_id>"` serves as agent self-memory, and `fact_key = "peer:<other_id>"` serves as peer model storage.

### 3.6 Context Seeds (TrustGraph Pattern)

A Context Seed is a portable, versioned knowledge package — structured data + vectors + retrieval policy bundled as a single artifact:

```yaml
# Context Seed definition (in manifest):
brain:
  seeds:
    - id: "medical_protocols_v3"
      version: 3
      source: "s3://brain-seeds/medical_protocols_v3.parquet"
      scope_path: "contextmed.protocols"
      retrieval_policy:
        default_top_k: 5
        rerank: true
        freshness_weight: 0.3
      auto_update: "weekly"
```

Seeds are imported into Brain's `knowledge_nodes` under the specified `scope_path`. Versioning enables rollback. This is a higher-level feature that builds on existing upsert infrastructure — **deferred to later phase**.

### 3.7 Worker Sandbox & Autonomous Security Scanning (Strix Pattern)

The ContextWorker executes autonomous pipelines (LLM distillation, Q-value updates, theory-of-mind generation) which introduces potential attack vectors via data poisoning (e.g., prompt injection embedded in episodic data).

To secure the worker environment, we integrate **Strix** — an autonomous AI-driven security testing agent — running within an isolated sandbox.

**Strix Sandbox Pipeline**:
1. During the Synthesis workflow, a dedicated `worker_sandbox` queue receives a mirror of newly generated knowledge nodes, peer models, and scheduled logic.
2. Strix operates autonomously against this logic, attempting prompt injections, privilege escalation (IDOR), and logic manipulation, providing concrete Proof-of-Concepts (PoCs) rather than static analysis warnings.
3. If Strix successfully exploits a vector:
   - The affected facts/experiences are immediately quarantined (`status = 'archived'`).
   - The compromised pathway is logged, and an alert is raised in the `ContextView` dashboard.

---

## 4. Integration with Graph Compiler

### 4.1 `pipeline: memory: true` — Concrete Implementation

When the `retrieval_augmented` template has `pipeline: memory: true`, the compiler auto-injects two nodes:

```
__start__ → [memory_load: platform/brain_memory_read] → intent_analyzer → ...sources... → synthesizer → [memory_save: platform/brain_memory_write] → __end__
```

**`memory_load`** (injected before first user-facing node):
1. `GetUserFacts(tenant_id, user_id)` → core facts (session-cached, TTL 5 min)
2. `GetRecentEpisodes(tenant_id, user_id, limit=5)` → recent context
3. `QueryExperiences(tenant_id, context_embedding, min_q=0.7, limit=3)` → relevant past successes
4. All injected into graph state under `state["memory"]`
5. Core facts formatted as `<core_memory>` block prepended to system prompt

**`memory_save`** (injected before `__end__`):
1. `AddEpisode(tenant_id, user_id, content=conversation_summary)` — always
2. `RecordExperience(tenant_id, agent_id, action, outcome)` — if graph succeeded
3. Fire-and-forget `auto_extract_memory()` — extracted facts piped through `Zero.ScanPII()` before storage

**Cost controls** (carried from Adaptive Agent Memory analysis):

| Parameter | Default | Purpose |
|:----------|:--------|:--------|
| `memory_auto_extract_model` | `anthropic/claude-haiku` | Cheapest model for extraction |
| `memory_auto_extract_min_messages` | 3 | Skip short exchanges |
| `memory_auto_extract_cooldown` | 60s | Per-user debounce |
| `memory_confidence_threshold` | 0.6 | Min confidence to store |
| `memory_max_core_facts` | 20 | Cap context window bloat (~500 tokens) |
| `memory_session_cache_ttl` | 300s | Facts cached per session, avoid repeated Brain calls |

### 4.2 Custom Graphs — Explicit Memory Nodes

For `template: custom`, agents explicitly add memory nodes:

```yaml
nodes:
  - name: "load_context"
    type: "platform"
    tool_binding: "brain_memory_read"
    config:
      scope_path: "contextmed.medical_records"    # spatial filter
      include_facts: true
      include_episodes: true
      include_experiences: true                   # Q-value ranked
      experience_min_q: 0.7
      state_output_key: "memory_context"

  - name: "analyze"
    type: "llm"
    config:
      state_input_mapping:
        user_query: "input"
        context: "memory_context"                 # memory injected into prompt

  - name: "save_result"
    type: "platform"
    tool_binding: "brain_blackboard_write"
    config:
      scope_path: "contextmed.analysis_results"
      ttl_seconds: 86400                          # 24h scratch data
      state_input_key: "analysis"
      state_output_key: "result_ref"              # UUID reference for downstream
```

### 4.3 Autonomous Graph — Memory-Aware Planning

Phase 7 Meta-Agent (autonomous graph generation) generates YAML that includes memory nodes. The agent has access to the `PlatformToolRegistry` catalog which lists `brain_memory_read`, `brain_blackboard_write`, `brain_experience_query` as available tools.

The Meta-Agent's system prompt includes:
```
Available memory operations:
- brain_memory_read: Load user facts, episodes, past experiences (Q-value ranked)
- brain_blackboard_write: Write intermediate results with scope_path + TTL
- brain_blackboard_read: Read by UUID reference
- brain_experience_query: Find historically successful approaches (Q-value > threshold)
- brain_experience_record: Record this execution's outcome for future learning
```

---

## 5. Execution Steps (Embedded ToDo)

### Phase A: Blackboard Infrastructure
*Depends on: Brain schema migrations*
- [x] **A.1** Create `blackboard_records` as **UNLOGGED** table + indexes (scope_path LTREE, TTL index). UNLOGGED eliminates WAL overhead for ephemeral scratch data
- [x] **A.2** Implement `WriteBlackboard` / `ReadBlackboard` gRPC RPCs. `ReadBlackboard` is strictly batched (`ids: [UUID, ...]`). Router maintains per-graph-run in-memory UUID cache to prevent N+1
- [x] **A.3** Add `blackboard_records` to RLS policies
- [ ] **A.4** Implement TTL expiration — **two-layer defense-in-depth**: (1) `pg_cron` job runs `DELETE FROM blackboard_records WHERE ttl_until < now()` every 60s — autonomous, zero dependency on Worker; (2) Worker synthesis workflow (Phase D.5) runs the same prune with metrics/logging. If Worker is down, pg_cron guarantees cleanup independently
- [ ] **A.5** Register `brain_blackboard_write` / `brain_blackboard_read` in PlatformToolRegistry
- [ ] **A.6** Tests for blackboard CRUD + RLS + TTL (including pg_cron fallback verification)

### Phase B: Experience Memory & Q-Values
*Depends on: Phase A*
- [ ] **B.1** Create `agent_experiences` as **monthly-partitioned** table (`PARTITION BY RANGE (created_at)`) + indexes. Retention: 6 months default, expired partitions dropped via `pg_partman` or Worker schedule
- [ ] **B.2** Implement `RecordExperience` / `QueryExperiences` / `UpdateExperienceQ` RPCs
- [ ] **B.3** Add to RLS policies (`tenant_tables` list in `_rls_policies()`)
- [ ] **B.4** Register `brain_experience_query` / `brain_experience_record` in PlatformToolRegistry
- [ ] **B.5** Implement fault classification in graph compiler error handler: `agent_fault` / `infra_fault` / `upstream_fault`. Only `agent_fault` triggers Q-value penalties
- [ ] **B.6** Implement scoped attribution: node_role-aware reward distribution (worker=local q_action, planner=q_hypothesis on path outcome, terminal=pipeline outcome, router=q_hypothesis on branch outcome)
- [ ] **B.7** Implement 4-source reward signal: (1) node execution (local), (2) session outcome (global with positional discount), (3) explicit user review (targeted), (4) pipeline outcome resolver (terminal node + planner attribution)
- [ ] **B.8** Implement positional discount for global session signals: `discount = 0.7^(distance_from_terminal)` — terminal node gets full weight, earlier nodes diminishing
- [ ] **B.9** Extract reward constants into tunable `reward_constants` config — all deltas named, none hardcoded. Calibrate after pilot
- [ ] **B.10** Implement memory lifecycle states: `active→confirmed→outdated→archived→contradicted→superseded→merged→deleted`. Status weights: confirmed=1.2×, active=1.0×, outdated=0.5×, archived=0.3×
- [ ] **B.11** Implement epsilon-greedy exploration: `exploration_rate=0.1` — 10% chance to surface below-threshold experiences
- [ ] **B.12** Tests for Q-value updates, fault classification, scoped attribution, positional discount, experience ranking, lifecycle transitions, exploration, spatial filtering

### Phase C: Compiler Memory Integration
*Depends on: Phase B + [Graph Compiler Phase 1](../router/high_graph_compiler.md)*
- [ ] **C.1** Implement `pipeline: memory: true` → auto-inject `memory_load`/`memory_save` nodes
- [ ] **C.2** `brain_memory_read` implements Retrieval Depth Tiers: `shallow` (facts only), `standard` (facts+episodes), `deep` (facts+episodes+experiences+multi-query), `research` (full history+LLM synthesis)
- [ ] **C.3** `brain_memory_write` records experience (with `client_id` if available) + fires auto-extract (fire-and-forget, never blocks response)
- [ ] **C.4** Auto-extracted facts piped through `Zero.ScanPII()` before storage — PII redacted or fact rejected. New facts created with `status='active'`
- [ ] **C.5** Cost controls: `memory_auto_extract_model` (Haiku), `min_messages` (3), `cooldown` (60s), `confidence_threshold` (0.6)
- [ ] **C.6** `experience_lookup: true` flag on LLM nodes — injects historical successes into prompt context with epsilon-greedy exploration
- [ ] **C.7** `pipeline: memory_depth: standard` manifest parameter → default retrieval tier
- [ ] **C.8** `pipeline: outcome_resolvers: [...]` manifest parameter → pluggable outcome matching
- [ ] **C.9** Tests: compiled graph with `memory: true` produces correct node injection, PII filtering, cost controls, retrieval tiers

### Phase D: Synthesis Workflow ("Sleep")
*Depends on: Phase B + [Graph Compiler §2.2 Worker Callback](../router/high_graph_compiler.md)*
- [ ] **D.1** Create `memory_synthesis` Temporal workflow in Worker with trigger modes (schedule, threshold, on_demand)
- [ ] **D.2** Episode compression activity (GetRecentEpisodes → LLM extract via Router callback → UpsertFact) with fact versioning (preserve old values as history)
- [ ] **D.3** Conflict resolution activity (contradictory facts → LLM arbitrate → winner stays `active`, loser → `contradicted`)
- [ ] **D.4** Q-value update activity (match experiences to outcomes → compute reward from all 5 sources)
- [ ] **D.5** Blackboard pruning activity (TTL expiration)
- [ ] **D.6** Peer model generation activity (analyze patterns → UpsertFact with `peer:` namespace)
- [ ] **D.7** Entity extraction activity (gBrain dream cycle — scan episodes → detect new entities → create facts with source_id='synthesis')
- [ ] **D.8** Staleness detection activity (flag facts with updated_at > 30d that have related recent episodes → mark `outdated`)
- [ ] **D.9** Pipeline outcome resolution activity (match pending external signals to tagged experiences → reward)
- [ ] **D.10** Register synthesis schedule + trigger mode in manifest `worker:` section
- [ ] **D.11** Tests for each synthesis activity + end-to-end workflow + trigger modes
- [ ] **D.12** Worker Sandbox (Strix): Deploy Strix container, configure autonomous vulnerability scanning against generated logic, quarantine vulnerable facts/experiences

### Phase E: Spatial Query Optimization
*Depends on: Phase A*
- [ ] **E.1** Formalize scope_path convention: `{project}.{domain}.{subdomain}`
- [ ] **E.2** Update Brain search to accept `scope_path` filter (ltree prefix match before vector search)
- [ ] **E.3** `brain_scope` config parameter on graph nodes → automatic spatial narrowing
- [ ] **E.4** Implement RRF Fusion scoring: `score = Σ(1/(60 + rank_i))` for hybrid vector+keyword search. Optional multi-query expansion at `deep`/`research` tiers
- [ ] **E.5** Intent-aware retrieval: LLM determines appropriate scope depth AND retrieval tier before search
- [ ] **E.6** Benchmark: spatial-first vs full vector search on 500K+ records. Measure per-tier latency and recall
- [ ] **E.7** **Ephemeral blackboard optimization**: Profile blackboard write/read volume. If short-TTL records (< 5 min) dominate I/O, evaluate Redis as hot-path cache for ephemeral graph state (key=UUID, TTL=native Redis EXPIRE). PostgreSQL remains source-of-truth for durable records (TTL > 5 min) and any record requiring spatial filtering (ltree), RLS, or embedding search. This is a **post-launch optimization** — Phase A starts with PostgreSQL-only

### Phase F: Context Seeds (Deferred)
- [ ] **F.1** Define seed manifest format (YAML)
- [ ] **F.2** Seed import pipeline (S3/R2 → Brain upsert with scope_path)
- [ ] **F.3** Versioned seed management (rollback, diff)
- [ ] **F.4** Auto-update mechanism via Worker schedule

### Phase G: Observability & Management (ContextView)
*Depends on: Phase B + Phase C*
- [ ] **G.1** User Facts Browser (`/admin/memory/facts/?tenant=default&user=user-123`) — table: fact_key, fact_value, confidence, source_id, updated_at. Actions: Edit, Delete, **Verify** (→ Q-value +0.3), **Reject** (→ Q-value -0.5), **Correct** (replace + confidence=1.0). Filter by source: manual / auto_extract / distillation / synthesis
- [ ] **G.2** Experience Browser (`/admin/memory/experiences/`) — table: agent_id, action_type, q_composite, context_summary, created_at. Actions: Review outcome, override Q-values. Sort by Q-value (surface worst performers)
- [ ] **G.3** Memory Stats Dashboard (`/admin/memory/stats/`) — per-tenant metrics: total episodes / facts / experiences, episodes per day (timeline), facts by source (pie: manual vs auto vs distilled), Q-value distribution (histogram), distillation history
- [ ] **G.4** MCP Server tools — `get_user_facts(user_id, tenant_id)`, `delete_user_fact(user_id, fact_key)`, `review_experience(experience_id, verdict)`, `get_memory_stats(tenant_id)`, `trigger_synthesis(tenant_id, user_id)` (on-demand distillation)
- [ ] **G.5** View review verdicts → Brain `UpdateExperienceQ` → closes the reward signal loop

### Phase H: Field-Level Encryption (Shield Integration)
*Depends on: Phase A + [Shield Phase 6](../shield/high_secrets_vault_and_encryption.md)*
- [ ] **H.1** Schema migration: add `action_data_encrypted`, `action_data_summary`, `encryption_kid` to `agent_experiences`. Add `content_encrypted`, `content_summary`, `encryption_kid` to `blackboard_records`. Add `fact_value_encrypted`, `encryption_kid` to `user_facts`
- [ ] **H.2** Brain write path: `RecordExperience` → `Zero.ScanPII()` → extract summary → `Shield.Encrypt()` → INSERT with encrypted blob + plaintext summary. Plaintext `action_data` column set to NULL
- [ ] **H.3** Brain write path: `WriteBlackboard` → same encrypt-before-insert pattern for `content` → `content_encrypted`
- [ ] **H.4** Brain write path: `UpdateUserFact` → same pattern for `fact_value` → `fact_value_encrypted`. `fact_key` stays plaintext for query/dedup
- [ ] **H.5** Brain read path: `QueryExperiences` / `QueryTrainingExperiences` → `Shield.Decrypt()` only if requesting token's tenant_id matches. Return decrypted `action_data` in gRPC response
- [ ] **H.6** Brain read path: `ReadBlackboard` → decrypt `content` on read
- [ ] **H.7** Redis cache layer: cache decrypted experiences with TTL=5min keyed by `(tenant_id, experience_id)` — avoid re-decrypting on rapid sequential reads
- [ ] **H.8** ContextView integration: Experience Browser / Facts Browser show summaries by default. "Show Details" button triggers decrypt-on-demand via Shield. Platform admin → "🔒 Encrypted"
- [ ] **H.9** Extend Shield's `RotateTenantKeyWorkflow` to re-encrypt Flat Memory tables (`agent_experiences`, `blackboard_records`, `user_facts`) alongside `agent_traces`
- [ ] **H.10** Data migration: one-time Temporal workflow encrypts all existing plaintext records with tenant's current key. Drop plaintext columns after migration verified
- [ ] **H.11** Tests: encrypt/decrypt round-trip, cross-tenant decrypt rejection, key rotation re-encryption, View summary vs detail access, cache TTL expiry

---

## 6. Security Model

### 6.1 Defense-in-Depth Layers

| Layer | Mechanism | Status | Threat Addressed |
|:------|:---------|:-------|:----------------|
| **Transport** | ContextToken in every gRPC call | ✅ Exists | Unauthenticated access |
| **Application** | `tenant_id` + `user_id` WHERE filters | ✅ Exists | Cross-tenant data leaks |
| **Database (RLS)** | `SET LOCAL app.current_tenant = '...'` before every query | ✅ Production | DBA / SQL injection bypass |
| **Field-Level Encryption** | Sensitive JSONB columns encrypted via `Shield.Encrypt()` before INSERT | 🔧 Phase H | DBA reads plaintext business data from JSONB columns |
| **PII protection** | Auto-extracted facts → `Zero.ScanPII()` before storage | 🔧 Phase C.4 | PII leaks into memory |
| **Fact poisoning** | All auto-extracted facts get `confidence < 1.0` + `source_id` tracking. Admin review in View | ✅ Via confidence + source_id | Adversarial prompt injection into facts |
| **Blackboard** | `scope_path` validates against token's allowed scopes | 🔧 New | Cross-graph data access |
| **Experiences** | Q-value writes only by the recording agent's tenant | 🔧 Via RLS | Q-value manipulation |
| **Synthesis** | Worker callbacks use attenuated tokens (router:execute_node) | 📋 From [Graph Compiler §2.2](../router/high_graph_compiler.md) | Worker privilege escalation |
| **Worker Sandbox** | Autonomous vulnerability scanning via Strix against generated logic and facts | 🔧 Phase D.12 | Logic poisoning in synthesis |

**RLS status**: Fully implemented. `_rls_policies()` generates correct SQL. `set_tenant_context()` sets `app.current_tenant` + `app.current_user` via `SET LOCAL`. `tenant_connection()` context manager applies this on every query. `brain_app` / `brain_admin` roles exist. New tables (`blackboard_records`, `agent_experiences`) need one line each in `tenant_tables` list.

### 6.2 Field-Level Encryption via Shield

**Problem**: Flat Memory stores **real business data** in JSONB columns:
- `agent_experiences.action_data` — full LLM prompt+response (product names, prices, medical records)
- `blackboard_records.content` — inter-agent shared state (may contain domain data)
- `user_facts.fact_value` — user preferences, agent self-models, peer assessments
- `episodic_events.content` — conversation fragments

Even with RLS, a DBA or anyone with `SELECT` access to PostgreSQL can read this plaintext. RLS protects against application-layer cross-tenant access, but not against direct database inspection.

**Solution**: Extend [Shield Phase 6 (Per-Tenant Trace Encryption)](../shield/high_secrets_vault_and_encryption.md) pattern to all Flat Memory tables.

```
Write path (Brain receives data via gRPC):

  Router/Worker → Brain gRPC → RecordExperience(action_data={...})
       │
       ├── 1. Zero.ScanPII(action_data)          -- redact PII first
       ├── 2. Extract summary (for View/search):
       │      context_summary = "Product match: Marmot → #42 (0.95)"
       ├── 3. Shield.Encrypt(json.dumps(action_data), tenant_id)
       │      → encrypted_blob (BYTEA) + encryption_kid
       ├── 4. INSERT INTO agent_experiences:
       │        action_data_encrypted = encrypted_blob
       │        action_data_summary = {action_type, model, tokens_used, timing_ms}
       │        encryption_kid = "traverse-v2"
       │        context_summary = "Product match: Marmot → #42 (0.95)"
       └── 5. action_data (plaintext JSONB) = NULL  -- never stored unencrypted

Read path (Experience query for distillation or agent prompt):

  Brain → Shield.Decrypt(encrypted_blob, kid)
       └── Only if requesting token has matching tenant_id
```

**Schema changes**:

```sql
-- agent_experiences: encrypt action_data
ALTER TABLE agent_experiences
    ADD COLUMN action_data_encrypted BYTEA,
    ADD COLUMN action_data_summary   JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN encryption_kid        TEXT;
-- action_data (plaintext) becomes NULL after migration, then dropped

-- blackboard_records: encrypt content  
ALTER TABLE blackboard_records
    ADD COLUMN content_encrypted BYTEA,
    ADD COLUMN content_summary   TEXT,
    ADD COLUMN encryption_kid    TEXT;

-- user_facts: encrypt fact_value
ALTER TABLE user_facts
    ADD COLUMN fact_value_encrypted BYTEA,
    ADD COLUMN encryption_kid       TEXT;
-- fact_key stays plaintext (needed for dedup/query)
-- fact_value (plaintext) → NULL after migration
```

**What stays plaintext** (needed for search/query/display):
- `context_summary` — human-readable, no sensitive data (e.g., "Product match: Marmot → #42")
- `action_data_summary` — structural metadata (`{action_type, model, tokens_used}`)
- `fact_key` — the key name (e.g., "preferred_language"), not the value
- `q_action`, `q_hypothesis`, `q_relevance` — numerical scores, no PII
- `scope_path`, `agent_id`, `graph_name` — structural metadata
- `embedding` vectors — lossy projections, not reversible to source text

**What gets encrypted** (contains real domain data):
- `action_data` → `action_data_encrypted` — full LLM I/O (products, medical records, etc.)
- `content` → `content_encrypted` — blackboard shared state
- `fact_value` → `fact_value_encrypted` — user/agent attribute values

**ContextView integration**: Same pattern as Shield Phase 6 §6.3:
- View dashboard shows `action_data_summary` by default (fast, no decryption)
- "Show Details" button triggers `Shield.Decrypt()` — only if user's token matches tenant
- Platform admin sees "🔒 Encrypted — only tenant admin can view"

### 6.3 Threat Model for Flat Memory

| # | Attacker | Access | What They Can Reach | Mitigation | Residual Risk |
|:--|:---------|:-------|:-------------------|:-----------|:-------------|
| FM-1 | **External hacker** | Network only | Nothing without valid ContextToken | gRPC + token verification | Low |
| FM-2 | **Malicious graph node** | Own LLM node execution | Own tenant's data only (RLS) | Token attenuation per-node, scope_path validation | Low |
| FM-3 | **DBA** | Full `SELECT` on Brain PostgreSQL | Encrypted blobs + plaintext summaries/metadata | Field-level encryption (Phase H). Cannot decrypt without Shield's Master Key | Low with FLE |
| FM-4 | **Rogue synthesis** | Worker process | Generate poisoned facts from adversarial episodes | Strix scanning (D.12), confidence < 1.0 for auto-generated facts, admin review in View | Medium |
| FM-5 | **Cross-tenant Q-value manipulation** | Graph execution for tenant A | Cannot write experiences for tenant B | RLS on `agent_experiences`, token tenant validation | Low |
| FM-6 | **Prompt injection via experience** | Crafted input that becomes high-Q experience | Injected text distilled into LoRA weights | Q-value threshold (0.9) + human confirmation + STaR rationale validation | Medium |
| FM-7 | **Memory poisoning via blackboard** | Write to blackboard with scope_path outside allowed scopes | Cross-graph data injection | scope_path validated against token's allowed_scopes at WriteBlackboard time | Low |
| FM-8 | **View admin credential theft** | ContextView login | Decrypt all tenant's encrypted fields via Shield | MFA for View admins, audit trail on every decrypt, session TTL | Medium |

### 6.4 Encryption Key Lifecycle

Flat Memory encryption uses the **same per-tenant key infrastructure** as Shield Phase 6 (agent_traces). No new key generation — Brain's tables share the tenant's encryption key:

```
Shield PgSecretStore:
  tenants/{tenant_id}/encryption_key_v{N}  →  per-tenant Fernet/Age key

Used by:
  ├── agent_traces.tool_calls_encrypted       (Shield Phase 6)
  ├── agent_experiences.action_data_encrypted  (Flat Memory Phase H)
  ├── blackboard_records.content_encrypted     (Flat Memory Phase H)
  └── user_facts.fact_value_encrypted          (Flat Memory Phase H)

Key rotation:
  RotateTenantKeyWorkflow (already defined in Shield Phase 6)
  → extended to re-encrypt Flat Memory tables alongside agent_traces
```

### 6.5 Performance Impact & Mitigations

| Operation | Impact | Mitigation |
|:----------|:-------|:-----------|
| **Write (encrypt before INSERT)** | +1-3ms per record (Fernet encrypt) | Negligible — Brain writes are already I/O-bound on PostgreSQL |
| **Read for agents (decrypt for prompt injection)** | +1-3ms per record | Cache decrypted experiences in Redis with TTL=5min (same as episodic cache). Shield.Decrypt called only on cache miss |
| **Read for training dataset** | +1-3ms × 5000 records = ~10s total | Acceptable — dataset synthesis is a nightly batch job, not latency-sensitive |
| **Vector search** | No impact — embeddings stay plaintext | Embedding is a lossy projection, not reversible to source |
| **ContextView browse** | No impact for summary view; +50-100ms for detail decrypt | Decrypt-on-demand, not bulk |

---

## 7. Migration from Adaptive Agent Memory Plan

This plan **supersedes** `high_adaptive_agent_memory.md`. All four phases are absorbed:

| Adaptive Memory Phase | Flat Memory Phase | What changed |
|:---------------------|:-----------------|:-------------|
| Phase 1: Core Memory Injection (Letta) | → Phase C.1–C.2 | Middleware → compiler-level auto-inject. Session caching preserved (TTL 5 min). Per-agent opt-in → `pipeline: memory: true/false` in manifest |
| Phase 2: LLM Distillation (Hindsight) | → Phase D.2 | Standalone Worker job → Temporal workflow activity with Router callback. Distillation prompt + confidence threshold preserved |
| Phase 3: Auto-Extract (Mem0) | → Phase C.3–C.5 | chat.py hook → `brain_memory_write` platform node. Fire-and-forget preserved. PII check via Zero added. All cost controls preserved: model (Haiku), min_messages (3), cooldown (60s), confidence (0.6) |
| Phase 4: Observability (View) | → Phase G | Expanded: Facts Browser + Experience Browser + Memory Stats + MCP tools + **review verdicts as reward signal** |

`high_adaptive_agent_memory.md` retains value as **implementation reference** — its Python code (Core Memory Formatter, Auto-Extract Module, Distillation Module) remains valid for implementing the corresponding Flat Memory phases.

The key upgrade: memory is no longer a **tool agents call** — it's a **medium agents inhabit**. Core Memory Injection moves from a middleware hack to a compiler-level feature.

---

## 8. Capacity Planning & DB Load Profile

To validate Brain PostgreSQL as a single point of truth without it becoming a throughput bottleneck (especially under Pass-by-Reference architecture), below is the structural capacity model for a minimal 1 CPU / 1 GB RAM VPS with NVMe storage.

### 8.1 Operation Cost Baseline
With `shared_buffers` at ~256 MB:
- **UNLOGGED `blackboard_records` INSERT**: ~0.05ms (no WAL)
- **Standard INSERT** (`episodes`, `experiences`): ~0.15ms
- **SELECT by UUID PK**: ~0.05ms
- **`pgvector` HNSW search** (1536-dim, 10K vectors): **3-7 ms**
- **Vector search with `ltree` scope restriction**: **2-5 ms**

**Bottleneck**: Vector search is the only operation with >1ms latency.

### 8.2 Scenario Profiles

| Scenario | DB Time (ms/run) | QPS / Peak Load | Real-World Concurrency Limit (1 CPU) |
|:---------|:-----------------|:----------------|:--------------------------------------|
| **Simple RAG (`pipeline: memory: true`)** <br/>*4 SELECTs, 1 Vector, 2 INSERTs.* | **~8 ms** | 1 vector search dominates. | **50–100 concurrent sessions**<br/>(Bot waits for LLM >99% of total 3s response time). |
| **Batch Enricher (20 products/batch)** <br/>*1 Vector, 40 INSERTs, 1 Episode.* | **~12 ms** | 43 DB ops, heavily constrained by 1 vector search. | **20–30 concurrent batches**<br/>(Can process 400-600 products/sec throughput globally). |
| **Autonomous DAG (10 sub-agents)** <br/>*11 Vectors, 20 UNLOGGED, 5 BATCH Reads.* | **~80 ms** | 11 vector searches dominate execution path. | **10–15 concurrent multi-agent meshes**<br/>(LLM inference time 10-20s masks DB latency). |

### 8.3 Scaling Limits & Walls
PostgreSQL on minimal hardware will effortlessly support the Flat Memory pattern for internal workflows, provided these boundaries are respected:
1. **The 50K Vector Envelope**: Once active `agent_experiences` exceed ~50,000, the HNSW index will evict from the 256 MB `shared_buffers`, degrading vector search to 15-30ms (NVMe limit).
2. **Mitigation**: `scope_path (ltree)` routing is critical Phase E optimization — it restricts the scanned vectors from 50K to 5K per tenant/domain, restoring sub-5ms performance.

---

## 9. Success Metrics

| Metric | Target | Source |
|:-------|:-------|:-------|
| Core memory injection latency | < 50ms per turn (with session caching) | Adaptive Memory Phase 1 |
| Auto-extract cost | < $0.001 per conversation turn | Adaptive Memory Phase 3 |
| Fact distillation accuracy | > 80% relevant facts (measured via View review) | Adaptive Memory Phase 2 |
| Episode storage reduction | > 70% episodes distilled after 30 days | Adaptive Memory Phase 2 |
| Q-value prediction accuracy | > 65% — experiences with q > 0.7 lead to successful outcomes | OpenExp |
| Spatial filtering speedup | > 10x vs full vector search on 500K+ records | MemPalace |
| Blackboard TTL compliance | 100% — no expired records persist > 1 hour past TTL | New |
| View review coverage | > 30% of auto-extracted facts reviewed within 7 days | Honcho |
| PII leak rate | 0 — no PII stored in user_facts without Zero.ScanPII pass | New |
| Lifecycle coverage | > 50% of auto-extracted facts reach `confirmed` within 14 days | OpenExp |
| Exploration discovery rate | > 5% of below-threshold experiences rehabilitated per month | OpenExp |
| Pipeline outcome resolution | > 80% of tagged experiences receive external outcome signal within 7 days | OpenExp |
| Entity auto-detection | > 70% of new entities in episodes detected during synthesis | gBrain |
| RRF recall improvement | > 15% recall improvement vs vector-only search at equal token budget | gBrain |

---

## 9. External Memory Type References

| Memory Type | Definition | Source Systems | Flat Memory Mapping |
|:-----------|:-----------|:--------------|:-------------------|
| **Episodic** | Session-based event records, timestamped | [SimpleMem](https://github.com/aiming-lab/SimpleMem) (dialogue stages), [Honcho](https://honcho.dev/) (messages), [gBrain](https://github.com/garrytan/gbrain) (timeline) | `episodic_events` table |
| **Semantic** | Distilled facts, entity attributes | SimpleMem (synthesized units), gBrain (compiled truth), [MemPalace](https://github.com/MemPalace/mempalace) (drawers) | `user_facts` table |
| **Procedural** | Action-outcome pairs with learned value | [OpenExp](https://github.com/anthroos/openexp) (Q-value experiences), Honcho (conclusions) | `agent_experiences` table |
| **Working/Blackboard** | Ephemeral shared state with TTL | [TrustGraph](https://github.com/trustgraph-ai/trustgraph) (context cores) | `blackboard_records` table |
| **Spatial** | Hierarchical navigation (Wing/Room) | MemPalace (palace structure), TrustGraph (ontology paths) | `scope_path LTREE` on all tables |
| **Peer/Social** | Models of other agents/users | Honcho (peer dynamics), gBrain (people pages), MemPalace (specialist agents) | `user_facts` with `peer:` namespace |
| **Compiled** | Best-current-understanding, periodically rewritten | gBrain (compiled truth above `---`) | `user_facts` (with lifecycle states) |
| **Context Seed** | Portable versioned knowledge package | TrustGraph (context cores) | Phase F: `brain.seeds` manifest |

### Research Papers & Source Links

- **SimpleMem**: [arXiv:2601.02553](https://arxiv.org/abs/2601.02553) — Semantic lossless compression, 43.24% F1 with 30× fewer tokens
- **OpenExp**: [arXiv:2603.07360](https://arxiv.org/abs/2603.07360) — Q-learning memory, outcome-based rewards, 5 reward paths
- **gBrain**: https://github.com/garrytan/gbrain — Compiled truth + timeline, dream cycle, entity-centric pages, RRF fusion
- **MemPalace**: https://github.com/MemPalace/mempalace — 96.6% LongMemEval (verbatim raw mode), wing/room spatial structure
- **Honcho**: https://honcho.dev/ | https://docs.honcho.dev/ — Peer dynamics, tiered reasoning depth, continuous dreaming, Neuromancer reasoning
- **TrustGraph**: https://github.com/trustgraph-ai/trustgraph — Graph-native infrastructure, context cores, ontology-structured retrieval
- **Strix**: https://github.com/usestrix/strix — Autonomous AI-driven security testing agent, worker sandbox vulnerability hunting
