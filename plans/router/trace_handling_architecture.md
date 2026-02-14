# Trace Handling Architecture — Router ↔ Brain ↔ Shield

> **Status**: PLAN
> **Created**: 2026-02-14
> **Scope**: Router, Brain, Core, Shield
> **References**: `../brain/agent_memory_system.md` (Episode/Trace/Fact model)

---

## 0. Consolidation

This plan **consolidates and supersedes** the observability and tracing aspects from:

| Plan | Location | What Was Covered | Status Here |
|------|----------|------------------|-------------|
| Observability & Provenance Tracing | `high_observability_provenance_tracing.md` | Trace primitives, span coverage, export targets | ✅ **Merged** — absorbed into Sections 2–4 |
| Secure Dispatcher Analysis | `secure_dispatcher_analysis.md` | Security guard node, tool permissions, checkpointing | ✅ **Referenced** — security guard retained, trace integration added |
| RAG Chatbot Security Hardening | `../shield/high_rag_chatbot_security_hardening.md` | Guard input node, Langfuse tags, security flags | ✅ **Referenced** — security events feed into traces |

The **Observability & Provenance plan** defined *what* to trace. This plan defines *how* it's persisted, *where* it flows, and *who enforces access*.

---

## 1. Problem Statement

### Current State

```
Router creates traces in Langfuse ─── works, but:
  • No local queryable trace storage (Admin has no gRPC API to traces)
  • No token verification for memory/trace writes
  • ContextUnit.provenance accumulates but is never persisted
  • ToolEventCallbackHandler collects tool_calls but discards after request
  • reflect_interaction() doesn't use access_token
  • No tenant isolation enforcement in memory writes
  • Shield audit.py logs to file, not queryable via Brain
```

### What This Plan Fixes

1. **Token enforcement** on every cross-service call (Priority 1)
2. **agent_traces table** in Brain for local trace persistence
3. **ContextUnit accumulation** throughout graph execution → persisted as trace
4. **Episode/Trace/Fact separation** — agents see curated episodes, ops see full traces
5. **Shield audit export** — security events enriched into traces, exportable to Elastic/S3

---

## 2. Token Enforcement — Priority 1

### 2.1 The Invariant

> **Every interaction with Brain, Shield, Zero, or external tools MUST carry and verify a ContextToken.**
> The token MUST be:
> - Extracted from `state.access_token` (minted at gRPC boundary in `dispatcher_service.py`)
> - Verified for permissions (`memory:write`, `trace:write`, `brain:read`, etc.)
> - Logged into the trace provenance chain (who accessed what, when, with which permissions)

### 2.2 Token Flow — End to End

```
┌──────────────────────────────────────────────────────────────────┐
│  1. gRPC BOUNDARY (dispatcher_service.py)                        │
│     ├── Extract ContextToken from grpc metadata                  │
│     ├── Verify: not expired, has execute permission               │
│     ├── mint_root() if security enabled → token with:             │
│     │   permissions: [dispatcher:execute, memory:read,            │
│     │                 memory:write, trace:write, brain:read]      │
│     │   allowed_tenants: [tenant_id from request]                 │
│     │   ttl_s: 300                                                │
│     └── set_current_access_token(token)                           │
│         + input_state["access_token"] = token                     │
│                                                                   │
│  2. GRAPH EXECUTION                                               │
│     ├── fetch_memory (reads) ──→ token.has_permission(memory:read)│
│     │   └── BrainClient passes token in gRPC metadata             │
│     │       └── Brain validates: tenant match, read permission    │
│     │                                                              │
│     ├── detect_intent → NO token needed (local computation)       │
│     ├── retrieve       → token.has_permission(brain:read)         │
│     ├── generate       → NO token needed (LLM call, not Brain)   │
│     │                                                              │
│     └── reflect (MUST RUN — imperative END node)                  │
│         ├── Episode write ──→ token.has_permission(memory:write)  │
│         ├── Trace write  ──→ token.has_permission(trace:write)    │
│         └── Facts write  ──→ token.has_permission(memory:write)   │
│                                                                   │
│  3. gRPC RETURN                                                   │
│     └── reset_current_access_token(token_ref)                     │
└──────────────────────────────────────────────────────────────────┘
```

### 2.3 Permission Model

| Permission | Used By | Grants |
|-----------|---------|--------|
| `dispatcher:execute` | Router service entry | Execute graph |
| `memory:read` | fetch_memory, recall_facts, recall_history | Read episodes, facts |
| `memory:write` | reflect, remember_fact, save_conversation_note | Write episodes, facts |
| `trace:write` | reflect (trace persistence) | Write to agent_traces |
| `brain:read` | retrieve node, RAG pipeline | Search knowledge_nodes |
| `brain:write` | upsert operations | Write to knowledge_nodes |
| `shield:check` | guard_input node | Shield firewall check |

### 2.4 Where Token Is Currently Missing

| Component | File | Issue | Fix |
|-----------|------|-------|-----|
| `reflect_interaction` | `rag_retrieval/reflect.py` | Creates MemoryManager without token, hardcodes tenant_id | Read `state["access_token"]`, pass to MemoryManager |
| `fetch_memory` | `rag_retrieval/memory.py` | Creates MemoryManager without token | Read `state["access_token"]`, extract tenant_id from token |
| `MemoryManager` | `core/memory.py` | BrainClient has no token parameter | Add `token` parameter, pass via gRPC metadata |
| `BrainClient` SDK | `contextcore/sdk/brain/*` | No token propagation to gRPC calls | Add `metadata` param with authorization header |
| `brain_memory_tools.py` | `modules/tools/brain_memory_tools.py` | Tools don't use access_token from runtime context | Use `get_current_access_token()` |
| `ToolEventCallbackHandler` | `cortex/callbacks/tool_handler.py` | Tool calls collected but never included in trace | Wire into reflect's trace data |

### 2.5 Token Verification + Logging

Every token verification MUST log to the trace provenance:

```python
# In MemoryManager or BrainClient:
def _verify_and_log(self, token: ContextToken, permission: str, operation: str) -> None:
    """Verify token and log to provenance chain."""
    if token is None:
        logger.warning("No token for %s — running in unsigned mode", operation)
        return
    
    if token.is_expired():
        raise PermissionError(f"Token expired for {operation}")
    
    if not token.has_permission(permission):
        raise PermissionError(f"Missing {permission} for {operation}")
    
    # Log to trace
    logger.info(
        "Token verified: op=%s perm=%s token_id=%s tenant=%s",
        operation, permission, token.token_id[:12], 
        ",".join(token.allowed_tenants) or "admin"
    )
```

---

## 3. ContextUnit Accumulation Through the Call Chain

### 3.1 Current State

ContextUnit has `provenance: list[str]` and `chain_of_thought: list[CotStep]`.

**Provenance is already accumulated** — every SDK call and transformer appends:
```python
# In interfaces.py:
unit.provenance.append(self.name)  # e.g. "transformer:taxonomy"

# In SDK:
provenance.append("sdk:brain_client:create_kg")
```

**But it's never saved.** The ContextUnit is used within a single request and discarded.

### 3.2 The Trace = Accumulated ContextUnit Snapshot

```
┌────────────────────────────────────────────────────┐
│  ContextUnit (travels through the call chain)       │
│                                                     │
│  trace_id: "abc-123"                                │
│  provenance: [                                      │
│    "router:entry",                                  │
│    "graph:rag_retrieval",                           │
│    "node:extract_query",                            │
│    "node:fetch_memory",                             │
│    "sdk:brain_client:get_recent_episodes",          │
│    "node:detect_intent",                            │
│    "node:retrieve",                                 │
│    "sdk:brain_client:search",                       │
│    "node:generate",                                 │
│    "node:reflect",                                  │
│    "sdk:brain_client:add_episode",                  │
│    "sdk:brain_client:log_trace",                    │
│  ]                                                  │
│  chain_of_thought: [                                │
│    CotStep(agent="rag", action="extract_query",     │
│            status="completed", timestamp=...)       │
│    CotStep(agent="rag", action="detect_intent",     │
│            result="rag_and_web", ...)               │
│    CotStep(agent="rag", action="generate",          │
│            result="completed", ...)                 │
│  ]                                                  │
│  metrics: UnitMetrics(                              │
│    latency_ms=890, tokens_used=1550, cost_usd=0.002)│
│                                                     │
│  ↓ At reflect_interaction() — SNAPSHOT saved as:    │
│                                                     │
│  1. agent_traces record (full telemetry)            │
│  2. episodic_events record (curated summary)        │
│  3. Langfuse span (already happening)               │
│                                                     │
└────────────────────────────────────────────────────┘
```

### 3.3 Does ContextUnit Travel Through Graphs Currently?

**Partially.** The LangGraph `AgentState` is the primary state carrier. ContextUnit is used for gRPC calls (Router→Brain), not as the in-graph state.

**Solution**: `reflect_interaction()` reconstructs the trace from:
- `state.messages` → input/output summaries
- `state.intent`, `state.retrieval_queries` → decision metadata
- `state.retrieved_docs` → retrieval context (redacted)
- `state.access_token` → who requested
- `ToolEventCallbackHandler.tool_calls` → tool history
- `state.session_id`, `state.platform` → session context

This data is assembled into a trace record and persisted.

---

## 4. agent_traces Table — "Everything We Know About What Happened"

### 4.1 Schema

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
    langfuse_url    TEXT NULL,                  -- Direct link to Langfuse trace (if available)
    
    -- Extensible
    metadata        JSONB DEFAULT '{}',
    
    -- Timestamps
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at    TIMESTAMPTZ NULL
);

-- Indexes
CREATE INDEX IF NOT EXISTS agent_traces_tenant_idx    ON agent_traces (tenant_id);
CREATE INDEX IF NOT EXISTS agent_traces_user_idx      ON agent_traces (user_id);
CREATE INDEX IF NOT EXISTS agent_traces_session_idx   ON agent_traces (session_id);
CREATE INDEX IF NOT EXISTS agent_traces_started_idx   ON agent_traces (started_at DESC);
CREATE INDEX IF NOT EXISTS agent_traces_graph_idx     ON agent_traces (graph_name);
CREATE INDEX IF NOT EXISTS agent_traces_status_idx    ON agent_traces (status);
CREATE INDEX IF NOT EXISTS agent_traces_token_idx     ON agent_traces (token_id);
```

### 4.2 Why a Separate Table (Not episodic_events)

See `../brain/agent_memory_system.md` Section 2.4 for the full analysis. Summary:

| Aspect | Episode | Trace |
|--------|---------|-------|
| **Purpose** | Agent memory — "what I should remember" | Ops telemetry — "what happened system-wide" |
| **Content** | Curated summary for LLM context | Full telemetry: tools, tokens, latency |
| **Searchable by agents?** | YES — semantic search via embedding | NO — admin/debug only |
| **Embedding?** | YES — pgvector HNSW | NO — not needed |
| **Retention** | Long-term (user memory) | TTL-based (30–90 days) |
| **Access** | user_id + tenant_id scoped | admin/ops only |
| **PII concerns** | Minimal (curated) | Higher (tool I/O may contain data) |

### 4.3 Benefits of Local DB Table vs Only-Langfuse

| Benefit | Langfuse Only | agent_traces in Brain |
|---------|---------------|----------------------|
| Admin gRPC API | ❌ No | ✅ Yes — GetTraces, SearchTraces |
| SQL analytics | ❌ No | ✅ Yes — aggregate by tenant, graph, error rate |
| Cross-ref with episodes | ❌ Manual | ✅ episode_id FK |
| No vendor lock-in | ❌ Tied to Langfuse | ✅ We own the data |
| Export to Elastic/S3 | ❌ Langfuse format | ✅ Shield export (Section 6) |
| Works offline/air-gapped | ❌ No | ✅ Yes |
| Langfuse deep LLM traces | ✅ Yes | ⚠️ Summary only (langfuse_url link) |

**Design**: Brain stores structured trace summary. Langfuse stores deep LLM-level detail. Both linked by `trace_id`.

---

## 5. Episode / Trace / Fact — Three Outputs of reflect_interaction

### 5.1 The reflect Node (Graph END)

```python
async def reflect_interaction(state: AgentState) -> dict:
    """
    Mandatory END node. Produces three outputs:
    
    1. EPISODE → Brain.add_episode()
       - Curated summary for agent memory
       - Gets embedded, searchable by future queries
       - Visible to agents via compile_context()
       
    2. TRACE → Brain.log_trace()
       - Full telemetry for ops/admin
       - NOT embedded, NOT searchable by agents
       - Visible via Admin gRPC + Langfuse link
       
    3. FACTS → Brain.upsert_fact() (optional, LLM-driven)
       - Extracted user preferences/constraints
       - Persistent key-value store per user
    """
    # ─── Token ───
    token = state.get("access_token")
    tenant_id = _tenant_from_token(token)
    user_id = _user_from_state(state, token)
    
    # ─── Build summaries ───
    last_user_msg = _extract_last_human(state.messages)
    last_ai_msg = _extract_last_ai(state.messages)
    
    # ─── 1. EPISODE (agent memory) ───
    episode_summary = f"User: {last_user_msg[:200]}... Response: {last_ai_msg[:200]}..."
    episode_id = await manager.record_episode(
        user_id=user_id,
        tenant_id=tenant_id,
        content=episode_summary,
        session_id=state.session_id,
        metadata={"intent": state.get("intent", ""), "query": last_user_msg[:500]},
        token=token,  # ← Token verified inside
    )
    
    # ─── 2. TRACE (ops telemetry) ───
    await manager.log_trace(
        trace_id=trace_id,  # From ContextUnit or generated
        tenant_id=tenant_id,
        user_id=user_id,
        session_id=state.session_id,
        graph_name="rag_retrieval",
        input_summary=last_user_msg[:500],
        output_summary=last_ai_msg[:500],
        tool_calls=_collect_tool_calls(state),
        retrieval_info=_collect_retrieval_info(state),
        token_id=token.token_id if token else None,
        permissions_used=_collect_permissions_used(),
        security_flags=_collect_security_flags(state),
        duration_ms=_calculate_duration(state),
        token_usage=_collect_token_usage(state),
        episode_id=episode_id,
        status="completed",
        token=token,  # ← Token verified inside
    )
    
    # ─── 3. FACTS (optional) ───
    # Phase 2: LLM-based fact extraction from conversation
    
    return {}
```

### 5.2 What Agents See (at fetch_memory)

```
### Recent History
- [2026-02-14 01:30] User: які побічні ефекти від метформіну?... 
  Response: Метформін може спричинити ШКТ побічні ефекти...

### User Facts
- language: uk
- specialty: endocrinology
```

**NO trace telemetry** — no tool_calls, no latency, no cost, no token_id.

### 5.3 What Admin/Ops See (via GetTraces RPC or Admin UI)

```json
{
  "trace_id": "abc-123",
  "tenant_id": "nszu",
  "graph_name": "rag_retrieval",
  "input_summary": "які побічні ефекти від метформіну?",
  "output_summary": "Метформін може спричинити ШКТ...",
  "tool_calls": [
    {"tool": "brain_search", "latency_ms": 45, "results": 3},
    {"tool": "web_search", "latency_ms": 200, "results": 5}
  ],
  "token_id": "tok_abc...",
  "permissions_used": ["brain:read", "memory:write", "trace:write"],
  "security_flags": [],
  "duration_ms": 890,
  "token_usage": {"prompt": 1200, "completion": 350, "model": "gpt-4o"},
  "cost_usd": 0.0023,
  "episode_id": "ep-456",
  "langfuse_url": "https://langfuse.example/trace/abc-123",
  "status": "completed"
}
```

---

## 6. Shield Integration — Audit Export

### 6.1 Current State

`contextshield/audit.py` has `AuditTrail` → writes JSON-lines to file:
- `AuditEventType`: SHIELD_CHECK, TOKEN_MINT, POLICY_DENY, PII_MASK, etc.
- Phase 2 (planned): ClickHouse export
- Phase 3 (planned): S3/R2 archival

`contextshield/telemetry.py` has OpenTelemetry spans for Shield operations.

### 6.2 How Shield Feeds Into Traces

```
Shield IS NOT a trace storage system.
Shield IS a security event producer.

Shield → produces AuditEvents → enriches agent_traces.security_flags
Shield → produces OTEL spans → correlates via trace_id with Langfuse

ContextShield does NOT replace Brain agent_traces.
ContextShield ENRICHES traces with security context.
```

Flow:
```
User Request → Router
  ├── guard_input (Shield check)
  │   ├── shield.check(user_input) → allowed/blocked
  │   ├── AuditTrail.log_shield_check(...)  → JSON-lines file
  │   ├── OTEL span (shield_span)           → correlates with trace_id
  │   └── security_flags added to state     → picked up by reflect
  │
  ├── ... graph execution ...
  │
  └── reflect_interaction
      └── brain.log_trace(
            security_flags=state.get("security_flags", []),
            ...)
```

### 6.3 Export connectors (Shield Phase 2–3)

Shield's planned export targets:
- **ClickHouse** — for aggregate analytics on security events
- **S3/R2** — for long-term archival
- **Elastic** — for full-text search across audit events

These export **security audit events**, not full agent traces. The agent traces live in Brain. If an operator wants full traces exported to Elastic, the path is:

```
Brain agent_traces → Admin gRPC GetTraces → Export Agent → Elastic
                                              ↑
                                    ContextWorker schedule
                                    or Brain Admin API
```

This is a **separate concern** from Shield audit. Shield exports security events. Brain exports agent traces. Both can go to Elastic, but through different connectors.

---

## 7. Cross-Service Trace Correlation

```
┌──────────────────────────────────────────────────────────────────┐
│                    TRACE CORRELATION                              │
│                                                                   │
│  trace_id (UUID) is the universal correlator:                     │
│                                                                   │
│  ┌──────────────┐  trace_id  ┌──────────────┐                    │
│  │  Brain        │ ────────→ │  agent_traces │ (structured log)   │
│  │  PostgreSQL   │ ────────→ │  episodes     │ (agent memory)     │
│  └──────────────┘            └──────────────┘                     │
│         │                                                         │
│    trace_id                                                       │
│         │                                                         │
│  ┌──────────────┐  trace_id  ┌──────────────┐                    │
│  │  Langfuse     │ ────────→ │  LLM spans   │ (tokens, prompts)  │
│  │  Cloud        │           │  RAG spans   │ (retrieval detail)  │
│  └──────────────┘            └──────────────┘                     │
│         │                                                         │
│    trace_id                                                       │
│         │                                                         │
│  ┌──────────────┐  trace_id  ┌──────────────┐                    │
│  │  Shield       │ ────────→ │  OTEL spans  │ (firewall checks)  │
│  │  Telemetry    │ ────────→ │  Audit file  │ (JSON-lines)       │
│  └──────────────┘            └──────────────┘                     │
│                                                                   │
│  Admin clicks trace → sees:                                       │
│  1. Brain: structured summary + who/what/when                     │
│  2. Click langfuse_url → deep LLM detail                         │
│  3. Click shield events → security audit                          │
│                                                                   │
└──────────────────────────────────────────────────────────────────┘
```

---

## 8. Implementation Order

### Phase 1: Token Enforcement (Priority 1)

- [ ] Add `token` parameter to `MemoryManager.__init__()` and all methods
- [ ] `reflect_interaction()`: read `state["access_token"]`, extract tenant_id
- [ ] `fetch_memory()`: read `state["access_token"]`, pass to MemoryManager
- [ ] `brain_memory_tools.py`: use `get_current_access_token()` in all tools
- [ ] `BrainClient` SDK: add `_metadata_with_token()` helper for gRPC calls
- [ ] Brain gRPC handlers: validate token on all write operations
- [ ] Log every token verification with operation name + trace_id
- [ ] Tests: verify PermissionError on expired/wrong tokens

### Phase 2: agent_traces Table + Persistence

- [ ] Add `agent_traces` DDL to `schema.py` `_core_schema()`
- [ ] Alembic migration for existing databases
- [ ] Brain storage: `TracesMixin` with `log_trace()`, `get_traces()`, `search_traces()`
- [ ] Brain handler: `LogTrace`, `GetTraces`, `SearchTraces` RPCs
- [ ] `BrainClient` SDK: `TraceMixin` with `log_trace()`, `get_traces()`
- [ ] Brain proto: add new RPCs (backward compatible)

### Phase 3: Enriched reflect_interaction

- [ ] Collect tool_calls from ToolEventCallbackHandler (wire callback → state)
- [ ] Collect retrieval_info from state.retrieved_docs
- [ ] Collect security_flags from state (if guard_input ran)
- [ ] Build trace record with full telemetry
- [ ] Persist episode (curated) + trace (full) in parallel
- [ ] Link episode_id in trace record
- [ ] Add Langfuse trace URL to trace record (when available)

### Phase 4: Shield Enrichment

- [ ] Add `security_flags` to AgentState
- [ ] guard_input node populates security_flags from Shield result
- [ ] reflect picks up security_flags and includes in trace
- [ ] Shield AuditTrail gets `trace_id` parameter for correlation

### Phase 5: Admin API

- [ ] Wire `GetTraces`/`SearchTraces` into AdminService
- [ ] Add Langfuse cross-reference link generation
- [ ] Admin UI component for trace viewer (ContextView)

---

## 9. Definition of Done

- [ ] Every Brain/MemoryManager call verifies ContextToken with correct permission
- [ ] Token verification is logged with trace_id, operation, and permission name
- [ ] PermissionError raised on expired/wrong tokens (when security enabled)
- [ ] `agent_traces` table exists and receives records from reflect_interaction
- [ ] `episodic_events` stores curated summaries only (no telemetry noise)
- [ ] Traces include: tool_calls, retrieval_info, token_id, permissions_used
- [ ] Shield security_flags included in traces when guard_input runs
- [ ] Admin can query traces via gRPC
- [ ] Langfuse trace_id matches agent_traces.id for cross-reference
- [ ] All existing tests pass
