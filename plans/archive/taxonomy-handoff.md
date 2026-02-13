---
title: Taxonomy System - Context Document
status: handoff
created: 2025-01-26
purpose: Transfer context to another chat/agent for continuation
---

# Taxonomy System Implementation - Context Handoff

## Overview

Реалізація системи нормалізації таксономії для e-commerce платформи Traverse. Система класифікує товари постачальників (категорії, кольори, розміри) з використанням AI.

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              ContextBrain DB                                 │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────┐  │
│  │ catalog_taxonomy │  │ gardener_pending│  │ knowledge_nodes (pgvector)  │  │
│  │ (Gold Standard)  │  │ (Review Queue)  │  │ (Semantic Search)           │  │
│  └─────────────────┘  └─────────────────┘  └─────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
         ▲                       ▲ WRITE                     
         │ READ                  │                           
┌────────┴────────────┐ ┌────────┴─────────────────────────────────────────────┐
│  ContextCommerce    │ │                   ContextWorker                       │
│  (Django PIM)       │ │  Gardener Agent (Daemon)                              │
│                     │ │  - Polls gardener_pending                             │
│  - harvester_run    │ │  - Enriches via LLM (ContextRouter)                   │
│    → TaxonomyService│ │  - Writes proposals back                              │
│    → BrainClient    │ │                                                       │
└─────────────────────┘ └───────────────────────────────────────────────────────┘
         │                                     │
         └─────────────────┬───────────────────┘
                           ▼
                   ContextRouter
                   (LLM Gateway)
                   - LangTrace integration
                   - Cost tracking
```

---

## ✅ COMPLETED

### ContextWorker (`/home/oleksii/Projects/cu/contextworker`)

| File | Description |
|------|-------------|
| `src/contextworker/registry.py` | Agent registry with async support, BaseAgent class |
| `src/contextworker/config.py` | Pydantic config with env loading |
| `src/contextworker/__main__.py` | CLI: `python -m contextworker --agent gardener` |
| `src/contextworker/agents/gardener.py` | **FULL IMPLEMENTATION**: polling, DB queries, LLM calls |
| `src/contextworker/agents/harvester.py` | Temporal worker stub |
| `src/contextworker/agents/lexicon.py` | Content research stub |
| `.env.example` | All environment variables |
| `README.md`, `contextworker-fulldoc.md` | Documentation |

**Gardener Agent Features:**
- Async polling loop with configurable interval
- Fetches from `gardener_pending` (Brain DB)
- Enriches with product context from Commerce DB
- Calls ContextRouter for LLM classification
- Saves proposals back to Brain DB

### ContextCommerce (`/home/oleksii/Projects/cu/contextcommerce`)

| File | Description |
|------|-------------|
| `src/harvester/services/brain_client.py` | BrainTaxonomyClient - keyword search, pending queue |
| `src/harvester/utils/normalizer.py` | TaxonomyService using Brain |
| `src/harvester/management/commands/harvester_run.py` | Queues unmatched items to Gardener |
| `config/settings.py` | Brain config added |
| `.env.example` | Brain env vars |
| `src/harvester/skills/taxonomy_manager/SKILL.md` | Usage documentation |

**Deleted (wrong approach):**
- `src/worker/taxonomy_enricher.py`
- `src/worker/base.py`
- `src/worker/models.py`
- `src/worker/admin.py`
- `src/harvester/services/llm_matcher.py`

### Agent Documentation

**ContextWorker:**
| File | Description |
|------|-------------|
| `.agent/skills/gardener_agent/SKILL.md` | Full Gardener agent skill with prompts, tables, config |
| `.agent/workflows/run-gardener.md` | How to run Gardener (with turbo annotations) |
| `.agent/workflows/add-agent.md` | How to add new agents |
| `.agent/rules/contextworker-rules.md` | Code style, naming, security rules |

**ContextCommerce:**
| File | Description |
|------|-------------|
| `.agent/workflows/taxonomy-import.md` | Full taxonomy import flow |
| `.agent/rules/taxonomy-rules.md` | Taxonomy integration rules |
| `src/harvester/skills/taxonomy_manager/SKILL.md` | Updated taxonomy manager skill |

---

## ❌ TODO - Requires Implementation

### 1. Vector Search in Taxonomy ✅ IMPLEMENTED

**What was added:**

1. **Migration:** `contextbrain/migrations/versions/0003_taxonomy_embedding.py`
   - Adds `embedding VECTOR(768)` column
   - Creates HNSW index for fast similarity search

2. **Schema:** Updated `contextbrain/storage/postgres/schema.py`
   - `catalog_taxonomy` now includes embedding column

3. **Client:** `BrainTaxonomyClient._vector_search()` in Commerce
   - Gets query embedding via Router `/v1/embeddings`
   - Cosine similarity search with threshold
   - Returns `TaxonomyMatch` with confidence score

**Usage:**
```python
# Automatic - search_taxonomy tries keyword first, then vector
match = client.search_taxonomy("color", "dark blue", threshold=0.8)
# Returns: TaxonomyMatch(path='navy', confidence=0.92, source='vector')
```

**Dependencies:** 
- Run migration: `alembic upgrade head`
- Populate embeddings for existing taxonomy terms

---

### 2. ContextToken ACL ✅ IMPLEMENTED

**What was added:**

1. **ContextCore export:** Added `TokenBuilder`, `ContextToken` to `contextcore/__init__.py`

2. **Gardener integration:**
   - `_init_security()` - creates service token on startup
   - `_verify_permission()` - checks permissions before operations
   - Permissions: `gardener:read_pending`, `gardener:write_pending`, `commerce:read_products`

3. **Usage in code:**
```python
# Token created on init:
self.service_token = self.token_builder.mint_root(
    user_ctx={"service": "gardener"},
    permissions=["gardener:read_pending", "gardener:write_pending", "commerce:read_products"],
    ttl_s=86400 * 365
)

# Verified before each operation:
if not self._verify_permission("gardener:read_pending"):
    return 0
```

**To disable ACL:** Set `TokenBuilder(enabled=False)` or remove contextcore dependency.

---

### 3. Router as Package (not HTTP)

**Current:** HTTP calls to `CONTEXT_ROUTER_URL`

**Better approach:**
```python
# Instead of:
async with httpx.AsyncClient() as client:
    resp = await client.post(f"{self.router_url}/v1/chat/completions", ...)

# Use:
from contextrouter import RouterClient
client = RouterClient()
response = await client.generate(prompt, model="gemini-2.5-flash-lite")
```

**Benefits:** No network latency, simpler config, LangTrace automatic.

---

### 4. Langfuse Cost Tracking

**Good news:** ContextRouter already has **Langfuse** integration!

**Location:** `/home/oleksii/Projects/cu/contextrouter/src/contextrouter/core/config/providers.py`

```python
class LangfuseConfig(BaseModel):
    secret_key: str = ""
    public_key: str = ""
    host: str = "https://cloud.langfuse.com"
    environment: str = "development"
    service_name: str = "contextrouter"
```

**Environment variables:**
```bash
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com
LANGFUSE_ENVIRONMENT=production
LANGFUSE_SERVICE_NAME=contextrouter
```

**What Langfuse provides:**
- Automatic token counting
- Cost calculation per model
- Latency tracking
- Trace visualization
- Error rate monitoring

**What Worker needs:**
1. Pass trace_id from ContextUnit to Router calls
2. Query Langfuse API for cost/usage data
3. OR: Store usage from Router response in local table

**Option A: Use Langfuse directly (recommended)**
```python
# Router already logs to Langfuse
# Worker just needs to query Langfuse API for reports
from langfuse import Langfuse

langfuse = Langfuse()
traces = langfuse.fetch_traces(
    limit=100,
    from_timestamp=yesterday,
    tags=["gardener"]
)
total_cost = sum(t.output_cost for t in traces)
```

**Option B: Local tracking table**
```sql
CREATE TABLE worker_task_log (
    id SERIAL PRIMARY KEY,
    agent VARCHAR(50) NOT NULL,
    batch_id UUID,
    items_count INT,
    prompt_tokens INT,
    completion_tokens INT,
    total_tokens INT,
    cost_usd DECIMAL(10,6),
    model VARCHAR(100),
    status VARCHAR(20),
    error_message TEXT,
    duration_ms INT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

---

### 4. Langfuse Cost Tracking ✅ IMPLEMENTED

**Status:** Gardener now tracks usage metrics from LLM responses.

**What was added:**
- `total_items_processed`, `total_tokens_used`, `total_batches`, `failed_batches` counters
- Logs `LLM call: X tokens, Yms` after each call
- Summary logged on shutdown

**Langfuse in Router:** Already configured, automatic tracking.

---

### 5. Parallel Batches ✅ IMPLEMENTED

**What was added:**
```python
# Gardener now processes multiple batches in parallel:
parallel_batches = self.config.get("parallel_batches", 1)  # Default to 1
total_limit = self.batch_size * parallel_batches

# Uses asyncio.gather for concurrent LLM calls
tasks = [self._classify_via_llm(chunk) for chunk in enriched_chunks]
results = await asyncio.gather(*tasks, return_exceptions=True)
```

**Config:** `GARDENER_PARALLEL_BATCHES=2`

---

### 6. gRPC Instead of Direct DB (PLAN)

**Current:** Worker connects directly to both DBs

**Proto files exist:** `/home/oleksii/Projects/cu/contextcore/protos/`
- `brain.proto` - has `GetPendingVerifications`, `GetTaxonomy`, `UpsertTaxonomy`
- `commerce.proto` - needs `GetProductsForEnrichment` RPC

**Production approach:**
```
Worker → gRPC → BrainService → Brain DB
Worker → gRPC → CommerceService → Commerce DB
```

**Implementation steps:**

1. **Generate Python stubs:**
   ```bash
   cd contextcore
   python -m grpc_tools.protoc -I protos --python_out=src/contextcore/generated \
       --grpc_python_out=src/contextcore/generated protos/*.proto
   ```

2. **Brain gRPC server:** (in contextbrain)
   ```python
   class BrainServicer(brain_pb2_grpc.BrainServiceServicer):
       async def GetPendingVerifications(self, request, context):
           # Query gardener_pending, stream results
           ...
   ```

3. **Worker gRPC client:** (in contextworker)
   ```python
   async with grpc.aio.insecure_channel('brain:50051') as channel:
       stub = brain_pb2_grpc.BrainServiceStub(channel)
       async for unit in stub.GetPendingVerifications(request):
           yield unit
   ```

**Priority:** Low - direct DB works for single-deployment

---

### 7. Pydantic Consistency Check

**Worker:** ✅ Updated to Pydantic

**Check other services:**
- [ ] ContextRouter config
- [ ] ContextBrain config
- [ ] ContextCore SharedConfig

---

## Environment Variables

### ContextWorker
```bash
# Service
SERVICE_NAME=contextworker
LOG_LEVEL=INFO

# Databases
BRAIN_DATABASE_URL=postgres://user:pass@localhost:5432/traverse
COMMERCE_DATABASE_URL=postgres://user:pass@localhost:5432/traverse

# Router
CONTEXT_ROUTER_URL=http://localhost:8080
CONTEXT_ROUTER_MODEL=google/gemini-2.5-flash-lite

# Gardener
GARDENER_POLL_INTERVAL_SEC=60
GARDENER_BATCH_SIZE=50
GARDENER_PARALLEL_BATCHES=2
GARDENER_LOG_PATH=/var/log/contextworker/gardener.log
```

### ContextCommerce
```bash
CONTEXT_BRAIN_URL=localhost:50051
BRAIN_DATABASE_URL=postgres://user:pass@localhost:5432/traverse
BRAIN_CLIENT_MODE=db  # or 'grpc'
```

---

## Key Files Reference

### Brain DB Tables (need to exist)
- `catalog_taxonomy` - canonical terms with ltree paths
- `gardener_pending` - queue for unmatched items
- `knowledge_nodes` - embeddings for vector search (optional)

### Commerce DB Tables
- `harvester_dealerproduct` - supplier products
- `harvester_taxonomyterm` - DEPRECATED, migrate to Brain
- `harvester_taxonomymapping` - DEPRECATED, migrate to Brain

---

## How to Test

```bash
# 1. Import products (Commerce)
cd contextcommerce
python manage.py harvester_run abris --transform

# 2. Check pending queue (Brain)
psql $BRAIN_DATABASE_URL -c "SELECT * FROM gardener_pending WHERE status='pending'"

# 3. Run Gardener (Worker)
cd contextworker
python -m contextworker --agent gardener

# 4. Check proposals
psql $BRAIN_DATABASE_URL -c "SELECT * FROM gardener_pending WHERE status='proposed'"
```

---

## Priority Order for Next Steps

1. ~~**Langfuse/Cost Tracking**~~ ✅ DONE - Metrics in Gardener
2. ~~**Vector Search**~~ ✅ DONE - Migration 0003 applied
3. ~~**Parallel Batches**~~ ✅ DONE - asyncio.gather
4. ~~**ContextToken ACL**~~ ✅ DONE - Gardener token validation
5. **gRPC** - Plan documented (optional)
6. **Router as Package** - Not needed (optional)

## Summary

**All critical features implemented and tested:**

- ✅ Alembic migrations fixed (env.py + import paths)
- ✅ Migration 0003 applied (taxonomy embedding column)
- ✅ Gardener: metrics, parallel batches, ACL
- ✅ BrainTaxonomyClient: vector search
- ✅ TokenBuilder exported from contextcore

**Remaining:** gRPC is optional for production multi-service deployment.

---

## 🔍 Consistency Review (2026-01-26)

### ✅ Fixed Issues

| Issue | File | Fix |
|-------|------|-----|
| Missing `load()` method | `normalizer.py` | Added `load()` method that initializes Brain client |
| Domain name mismatch | `harvester_run.py` | Changed to use Brain schema names directly (`category`, `color`, `size`) |
| Missing `parallel_batches` config | `__main__.py` | Added to agent_config dict |
| Missing `tenant_id` filter | `brain_client.py` | Added tenant_id to all SQL queries |
| Hardcoded embedding model | `brain_client.py` | Made configurable via `EMBEDDING_MODEL` setting |
| Import errors in `__init__.py` | `utils/__init__.py` | Fixed class names, added backward compat aliases |
| Retry logic | `gardener.py` | ✅ Added exponential backoff (configurable `retry_max`, `retry_base_delay`) |
| Configurable timeout | `gardener.py` | ✅ Added `llm_timeout` config |
| Graceful shutdown | `gardener.py` | ✅ Added SIGTERM/SIGINT handlers with interruptible sleep |
| Health status | `gardener.py` | ✅ Added `AgentHealth` dataclass and `get_health()` method |

### 🟡 Remaining TODOs

| Priority | Item | Description |
|----------|------|-------------|
| OPT | Metrics export | Export to Prometheus/StatsD (agent has internal metrics, needs exporter) |
| OPT | gRPC mode | Use gRPC instead of direct DB (proto files ready in contextcore) |

### Files Modified This Session

```
contextcommerce/src/harvester/management/commands/harvester_run.py
contextcommerce/src/harvester/utils/normalizer.py
contextcommerce/src/harvester/utils/__init__.py 
contextcommerce/src/harvester/services/brain_client.py
contextworker/src/contextworker/__main__.py
contextworker/src/contextworker/config.py
contextworker/src/contextworker/agents/gardener.py
contextworker/.env.example
```

### New Configuration Options

```bash
# gardener.py now supports:
GARDENER_LLM_TIMEOUT=30.0       # Request timeout in seconds
GARDENER_RETRY_MAX=3            # Max retry attempts
GARDENER_RETRY_BASE_DELAY=1.0   # Base delay for exponential backoff
```

### Health Status API

```python
# Get agent health status:
agent = GardenerAgent(config)
health = agent.get_health()
# Returns: {
#   "status": "running",
#   "last_poll_at": "2026-01-26T15:30:00",
#   "last_error": null,
#   "items_processed": 150,
#   "batches_completed": 3,
#   "batches_failed": 0,
#   "uptime_seconds": 3600.5
# }
```

---

## gRPC Status

**Current:** Direct DB connections (works for single-deployment)

**Proto files exist:** `contextcore/protos/`
- `brain.proto` - `GetPendingVerifications`, `GetTaxonomy`, `UpsertTaxonomy`
- `commerce.proto` - `GetProduct`, `TriggerImport`, `RunMatching`

**When to implement:**
- Multi-service deployment with separate Brain/Commerce instances
- Network isolation requirements
- Service mesh integration

**Not needed for:** Single-machine deployment, dev/staging environments
