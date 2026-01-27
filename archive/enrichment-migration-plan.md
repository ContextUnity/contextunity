---
title: Enrichment Pipeline - Migration & Cleanup Plan
status: active
created: 2025-01-26
---

# Enrichment Pipeline: Migrate & Delete Plan

## Key Design Decisions

### 1. Gardener → Knowledge Graph: Як саме?

```
Gardener graph:
  1. extract_technologies_node:
     - LLM витягує: ["Gore-Tex Pro", "Vibram Megagrip", "Primaloft Gold"]
     - Для кожної технології:
       a. Пошук в knowledge_nodes (чи існує?)
       b. Якщо ні → створити node з embedding
       c. Створити edge: product_id --[USES]--> tech_id

  2. update_kg_node:
     - Записати edges в knowledge_edges
     - Оновити enrichment["kg"]["status"] = "done"
```

**Конкретний SQL:**
```sql
-- 1. Upsert technology node
INSERT INTO knowledge_nodes (tenant_id, node_type, name, embedding, metadata)
VALUES ('traverse', 'technology', 'Gore-Tex Pro', [embedding], '{"category": "membrane"}')
ON CONFLICT (tenant_id, node_type, name) DO NOTHING
RETURNING id;

-- 2. Create edge
INSERT INTO knowledge_edges (tenant_id, source_type, source_id, relation, target_type, target_id)
VALUES ('traverse', 'product', '12345', 'USES', 'technology', 'gore-tex-pro');
```

### 2. Enrichment = Single JSON Field

```python
# DealerProduct.enrichment structure:
{
    "taxonomy": {
        "status": "done",
        "result": {
            "category": "outdoor.jackets.winter",
            "color": "navy",
            "size": "XL",
            "gender": "unisex"  # NEW: male, female, unisex, kids
        },
        "tokens": 120,
        "at": "2025-01-26T18:00:00Z"
    },
    "ner": {
        "status": "done",
        "result": {
            "product_type": "Куртка",
            "model_name": "Beta AR",
            "brand": "Arcteryx"
        }
    },
    "params": {
        "status": "pending"
    },
    "tech": {
        "status": "done",
        "result": ["Gore-Tex Pro", "Primaloft"]
    },
    "kg": {
        "status": "done",
        "relations": [
            {"relation": "USES", "target": "technology:gore-tex-pro"},
            {"relation": "MADE_BY", "target": "brand:arcteryx"}
        ]
    }
}
```

### Gender Taxonomy (Simple)

For clothing, gender mapping is straightforward:

| Value | Description |
|-------|-------------|
| `male` | Чоловічий одяг |
| `female` | Жіночий одяг |
| `unisex` | Унісекс (default for outdoor) |
| `kids` | Дитячий одяг |

Extracted from:
- Product name: "Жіноча куртка" → female
- Category: "Дитяче взуття" → kids
- Params: `{"Стать": "Чоловіча"}` → male

**Переваги:**
- Один запит для перевірки всіх статусів
- Легко додати нові types без міграції
- Результати і статуси разом

### 3. Ontology — Де контракт?

**В Router (contextrouter):**
```
contextrouter/
├── cortex/
│   └── ontology/
│       ├── relations.json      # Allowed relation types
│       └── entity_types.json   # Allowed entity types
```

**relations.json:**
```json
{
  "USES": {
    "source_types": ["product"],
    "target_types": ["technology", "material"],
    "description": "Product uses this technology/material"
  },
  "MADE_BY": {
    "source_types": ["product"],
    "target_types": ["brand"]
  },
  "IS_A": {
    "source_types": ["technology", "brand"],
    "target_types": ["category_node"]
  }
}
```

**Чому в Router?**
- Router = LLM processing = needs validation rules
- Brain = storage only = doesn't care about semantics
- Ontology = контракт для Gardener graph

### 4. Scheduler vs Event Trigger

**Тільки Scheduler (простіше):**
```
Harvester завантажує → products saved with status="raw"
                       enrichment = {} (empty = all pending)

Scheduler (кожні 15 хв):
  1. SELECT * FROM harvester_dealer_product 
     WHERE enrichment->>'taxonomy'->>'status' IS NULL
        OR enrichment->>'taxonomy'->>'status' = 'pending'
     LIMIT 100
  
  2. Process batch
  3. Update enrichment statuses
```

**Batch processing:**
```python
# contextrouter/cortex/graphs/gardener.py

async def fetch_pending_node(state):
    # Query products needing enrichment
    products = await db.execute("""
        SELECT id, name, category, description, enrichment
        FROM harvester_dealer_product
        WHERE 
            enrichment->>'taxonomy'->>'status' IS DISTINCT FROM 'done'
            OR enrichment->>'ner'->>'status' IS DISTINCT FROM 'done'
        ORDER BY created_at
        LIMIT %s
    """, state["batch_size"])
    
    # Group by task type for batching
    state["taxonomy_batch"] = [p for p in products if needs_taxonomy(p)]
    state["ner_batch"] = [p for p in products if needs_ner(p)]
    
    return state
```

**Event trigger НЕ потрібен:**
- Scheduler працює постійно
- Після import Scheduler автоматично підхопить нові products
- Немає складності з event системою

### 5. Commerce Role = Display Only

**Commerce НЕ викликає Router напряму.**

```
Architecture:

Worker:
  - Runs Harvester (import products)
  - Runs Scheduler (triggers Gardener)
  - Has database credentials
  
Router (as package in Worker):
  - Gardener graph
  - Reads/writes directly to DB
  - No HTTP/gRPC needed
  
Commerce:
  - Django admin UI
  - Shows DealerProduct with enrichment results
  - User approves/rejects via UI
  - NO enrichment logic here
```

---

## Deletion Plan: Remove Deprecated Code

### Phase 1: After New Gardener in Router Works

| Delete | Path | Why |
|--------|------|-----|
| Old Gardener | `contextworker/src/contextworker/agents/gardener.py` | Replaced by Router graph |
| Old BrainClient | `contextworker/src/contextworker/services/brain_client.py` | Uses Router's client |
| Old gardener_pending | `contextbrain/migrations/...gardener_pending.py` | Status is in DealerProduct.enrichment |

### Phase 2: After Full Migration

| Delete | Path | Why |
|--------|------|-----|
| Old taxonomy-handoff | `plans/commerce/taxonomy-handoff.md` | Replaced by enrichment-architecture.md |
| product-enrichment-pipeline.md | `plans/commerce/product-enrichment-pipeline.md` | Merged into enrichment-architecture.md |
| brain_client in Commerce | `contextcommerce/src/harvester/services/brain_client.py` | Commerce = display only |

### Phase 3: Database Cleanup

```sql
-- Remove deprecated gardener_pending table if exists
DROP TABLE IF EXISTS gardener_pending;

-- Remove old catalog_taxonomy columns if any
-- (check actual schema first)
```

---

## Migration Checklist

### Step 1: Apply Commerce Migration ✅
```bash
cd contextcommerce
uv run manage.py migrate harvester 0011_enrichment_status
```

### Step 2: Create Ontology Files in Router ✅
```
contextrouter/src/contextrouter/cortex/ontology/
├── relations.json      # USES, MADE_BY, etc.
└── entity_types.json   # product, technology, brand, etc.
```

### Step 3: Update Gardener Graph ✅
- [x] Reads DealerProduct with enrichment JSON field
- [x] Taxonomy classification (batched)
- [x] NER extraction (product_type, brand, model)
- [x] KG update (creates knowledge_edges)
- [x] Writes back to DealerProduct.enrichment
- [x] Sets status to pending_approval when done
- [x] Uses GardenerConfig from core config (no os.environ)
- [x] Loads prompts from external files (no hardcoded business logic)

### Step 3.5: Add GardenerConfig to Router ✅
- [x] `core/config/models.py`: GardenerConfig class (no paths!)
- [x] `core/config/main.py`: gardener field in Config

### Step 3.6: Move Prompts to Commerce ✅
- [x] `contextcommerce/src/harvester/config/prompts/` - prompt templates
- [x] Prompts NOT in Router (commerce-specific)
- [x] Worker config has `prompts_dir` field

### Step 4: Add Scheduler to Worker ✅
- [x] `contextworker/src/contextworker/scheduler.py` created
- [x] Uses APScheduler with IntervalTrigger
- [x] Reads `prompts_dir` and `tenant_id` from Worker config
- [x] Passes to `invoke_gardener()`

**Environment variables:**
```bash
GARDENER_POLL_INTERVAL_SEC=900  # 15 min
GARDENER_PROMPTS_DIR=/path/to/contextcommerce/src/harvester/config/prompts
TENANT_ID=traverse
```

### Step 5: Tests ✅
- [x] Router: `pytest tests/unit/cortex/graphs/test_gardener.py` - **10/10 passed**
- [x] Commerce: `manage.py check` - OK
- [x] Worker: Config + Scheduler imports - OK

### Step 5.1: E2E Test (pending deployment)
- [ ] Harvester imports product (status=raw, enrichment={})
- [ ] Scheduler triggers Gardener
- [ ] Gardener writes enrichment results
- [ ] Product status → pending_approval
- [ ] Commerce shows results in admin

### Step 6: Delete Old Code ✅
- [x] `rm contextworker/src/contextworker/agents/gardener.py`
- [x] `rm contextrouter/src/contextrouter/cortex/tools/brain_client.py`
- [x] `rm contextrouter/src/contextrouter/cortex/tools/commerce_client.py`
- [x] `rm contextrouter/src/contextrouter/cortex/prompts/` (moved to commerce)
- [ ] Archive old plans (low priority)

---

## LLM Model Selection

| Task | Model | Reason |
|------|-------|--------|
| **taxonomy** | `vertex/gemini-2.5-flash-lite` | Fast, cheap, classification |
| **NER** | `vertex/gemini-2.5-flash-lite` | Fast, cheap, extraction |
| **product_research** | `perplexity/sonar-pro` | Web search for specs/descriptions |
| **complex reasoning** | `vertex/gemini-2.5-flash` | When needed |

### Перепливень Model Flow:

```
Product → taxonomy (Gemini Lite) → NER (Gemini Lite) → research (Perplexity)
                ↓                       ↓                     ↓
          category, color         brand, model       specs, technologies
```

---

## Centralized Config (projects/traverse/)

All services read from ONE place:

```
projects/traverse/
├── .env                    # Secrets (DB, API keys)
├── config.toml             # Settings (models, paths, intervals)
└── harvester/
    ├── ontology/           # KG schema
    └── prompts/            # LLM templates
```

### How services load config:

```python
# Worker, Commerce, Router all do:
from pathlib import Path

PROJECT_DIR = Path(os.getenv("TRAVERSE_PROJECT_DIR", "/path/to/projects/traverse"))
dotenv.load_dotenv(PROJECT_DIR / ".env")

# Or via TOML:
import tomllib
with open(PROJECT_DIR / "config.toml", "rb") as f:
    config = tomllib.load(f)
```

---

## Rules Applied

### NO BUSINESS LOGIC IN PACKAGES
Created: `.agent/rules/no-business-logic-in-packages.md`

- Config classes have NO business defaults (empty string, no "traverse")
- Prompts loaded from external files, NOT hardcoded
- Examples loaded from taxonomy/DB at runtime
- os.environ access ONLY via config module

---

## File Structure After Migration (CORRECTED)

```
projects/traverse/harvester/        # Vendor-specific config (NOT in packages!)
├── config.toml                     # Harvester settings
├── ontology/
│   ├── relations.json              # KG relation types (USES, MADE_BY)
│   └── entity_types.json           # Entity types (product, technology)
└── prompts/
    ├── taxonomy_classification.txt # LLM prompt template
    └── ner_extraction.txt          # NER prompt template

projects/traverse/harvester/        # Vendor-specific (NOT in packages!)
├── config/
│   ├── settings.toml               # Schedule, paths
│   ├── brands.toml                 # Brand mappings
│   └── suppliers/*.toml            # Supplier configs
├── fetchers/*.py                   # Email/HTTP fetchers
├── transformers/*.py               # Data transformers
├── ontology/                       # KG schema
└── prompts/                        # LLM templates

contextworker/
├── src/contextworker/
│   ├── harvester/                  # Harvester module (moved from Commerce!)
│   │   ├── __init__.py
│   │   ├── config.py               # HarvesterConfig
│   │   ├── scheduler.py            # APScheduler for enrichment
│   │   ├── orchestrator.py         # Fetch → Transform → DB
│   │   └── suppliers/
│   │       ├── __init__.py
│   │       └── config.py           # Load supplier configs
│   └── config.py                   # WorkerConfig (legacy)

contextrouter/
├── src/contextrouter/
│   ├── core/config/models.py       # GardenerConfig (generic)
│   └── cortex/
│       ├── graphs/gardener.py      # Main enrichment graph
│       └── queue/                  # Shared Redis queue
│           └── enrichment_queue.py

contextcommerce/
├── src/harvester/
│   ├── models.py                   # DealerProduct with enrichment JSON
│   ├── admin.py                    # Display enrichment + status
│   ├── views.py                    # Approval UI + enqueue triggers
│   └── migrations/                 # DB schema (stays here!)
```

### Commerce Role (NOT display-only!)

Commerce can:
1. **Display** — show products, enrichment status, errors
2. **Trigger** — AG-UI actions enqueue to Router queue (priority=high)
3. **Approve** — change `pending_human` → `approved`
4. **Override** — manual corrections when AI fails

---

## Retry Logic

```python
# QueueItem.MAX_RETRIES = 3

# Спроба 1 → fail → retry_count=1 < 3 → requeue (low priority)
# Спроба 2 → fail → retry_count=2 < 3 → requeue (low priority)
# Спроба 3 → fail → retry_count=3 >= 3 → "pending_human"

result = await queue.mark_failed(product_id, tenant_id, error="...")
if result == "pending_human":
    # Update product status in DB for Commerce to display
    await db.update_product_status(product_id, "pending_human")
```

---

## Summary (FINAL)

| Question | Answer |
|----------|--------|
| Gardener → KG як? | Extract technologies → upsert nodes → create edges |
| enrichment field | Single JSON: `{taxonomy: {status, result}, ner: {…}, …}` |
| Ontology де? | `projects/traverse/harvester/ontology/` |
| Prompts де? | `projects/traverse/harvester/prompts/` |
| **Harvester logic** | **Worker** (orchestrator, scheduler, sync_images) |
| **Queue** | `contextrouter/cortex/queue/enrichment_queue.py` (shared) |
| Retry logic | 3 attempts, then `pending_human` |
| **Commerce role** | Display + Trigger (AG-UI) + Approve + Override |
| Migrations | Stay in Commerce (Django) |

## Token Permissions

### Harvester Token (Worker → Brain gRPC)

The Harvester worker needs a token with these permissions:

```python
HARVESTER_PERMISSIONS = [
    # DealerProduct operations
    "read:dealer_product",
    "write:dealer_product",
    
    # Price operations  
    "read:dealer_price",
    "write:dealer_price",
    
    # Image sync
    "read:product_images",
    "write:product_images",
    
    # Dealer management
    "read:dealer",
    "write:dealer",
]
```

### Gardener Token (Router → Brain gRPC)

```python
GARDENER_PERMISSIONS = [
    # Read products for enrichment
    "read:dealer_product",
    
    # Write enrichment results
    "write:enrichment",
    
    # KG operations
    "read:knowledge_nodes",
    "write:knowledge_nodes",
    "write:knowledge_edges",
]
```

### Commerce Token (Django → Brain gRPC for KG only)

```python
COMMERCE_PERMISSIONS = [
    # Read KG for display
    "read:knowledge_nodes",
    "read:knowledge_edges",
    
    # Queue operations
    "write:enrichment_queue",
]
```

**Note:** Commerce uses Django ORM for its own models (DealerProduct), 
but KG operations go through Brain gRPC.

## Architecture Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           Brain (gRPC :50051)                           │
│  ├── PostgreSQL (ONLY Brain connects directly!)                       │
│  ├── Token verification (read/write permissions)                       │
│  ├── Tenant isolation                                                   │
│  └── KG operations (nodes, edges)                                      │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│   Worker                          Router                                │
│   ├── Harvester                   ├── Enrichment Queue (Redis)        │
│   │   fetch() → transform()       │   shared by Worker + Commerce     │
│   │   ↓                          ↓                                    │
│   │   Brain gRPC (save)          Gardener Graph                       │
│   │                               ↓                                    │
│   └── Scheduler                   Brain gRPC (save enrichment)        │
│       enqueue() → Redis Queue                                          │
│                                                                         │
│   Commerce (Django)                                                     │
│   ├── Own DB (Django ORM) - DealerProduct, migrations                 │
│   ├── AG-UI → enqueue() → Router Queue                                │
│   ├── Approve: pending_human → approved                               │
│   └── KG operations → Brain gRPC                                      │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

## Project Configuration

```bash
# Worker/Router load project config:
PROJECTS_DIR=/home/user/projects
DEFAULT_PROJECT=traverse

# Usage:
python -m contextworker.harvester.run --project traverse --supplier vysota
python -m contextworker.harvester.run  # Uses DEFAULT_PROJECT
```

Project structure:
```
projects/traverse/
├── .env                    # Project secrets (loaded by services)
├── config.toml             # Project settings
└── harvester/
    ├── config/             # Supplier configs
    ├── fetchers/           # Supplier fetchers
    ├── transformers/       # Supplier transformers
    ├── prompts/            # LLM prompts
    └── ontology/           # KG schema
```

## Key API

```python
# Router (shared by all clients)
from contextrouter.cortex.queue import get_enrichment_queue

queue = get_enrichment_queue()
await queue.enqueue([1, 2, 3], tenant_id="traverse", priority="high")
await queue.get_queue_stats("traverse")  # {high: 0, normal: 5, low: 2, processing: 3}

# Worker Harvester
python -m contextworker.harvester.run --project traverse
```
