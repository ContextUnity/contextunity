---
title: Enrichment Pipeline - Deep Dive
status: draft
created: 2025-01-26
---

# Enrichment Pipeline: Архітектурний аналіз

## Питання для вирішення

1. Куди пише Harvester — Commerce чи Brain?
2. Pending per element чи per product?
3. Batch vs single item processing
4. Часткове збагачення (description ready, NER — ні)
5. ContextUnit для tracing
6. Cron scheduling

---

## 1. Harvester → куди пише?

### Поточна модель (Commerce-centric)

```
Harvester → Commerce.DealerProduct → Signal → Gardener
```

**Проблема:** 
- Commerce знає про product
- Brain знає про taxonomy/knowledge
- Потрібні 2 записи

### Нова модель (Brain-first для enrichment)

```
Harvester:
  1. → Commerce.DealerProduct (inventory, prices)
  2. → Brain.enrichment_queue (pending enrichment tasks)
  
Router/Gardener:
  1. ← Reads enrichment_queue
  2. → Writes enrichment results
  3. → Updates Commerce.DealerProduct (normalized fields)
```

### Таблиця: `enrichment_queue` (Brain)

```sql
CREATE TABLE enrichment_queue (
    id SERIAL PRIMARY KEY,
    
    -- What to enrich
    product_id TEXT NOT NULL,           -- Reference to Commerce
    tenant_id TEXT NOT NULL,
    
    -- Enrichment tasks (each can be pending/done)
    taxonomy_status VARCHAR(20) DEFAULT 'pending',    -- pending, processing, done, error
    ner_status VARCHAR(20) DEFAULT 'pending',
    params_status VARCHAR(20) DEFAULT 'pending',
    tech_status VARCHAR(20) DEFAULT 'pending',
    kg_status VARCHAR(20) DEFAULT 'pending',
    
    -- Raw inputs (for enrichment)
    raw_name TEXT,
    raw_category TEXT,
    raw_params JSONB,
    raw_description TEXT,
    
    -- Enrichment results
    taxonomy_result JSONB,     -- {canonical_category, color, size, confidence}
    ner_result JSONB,          -- {short_name, brand, model}
    params_result JSONB,       -- {weight: 450, material: "Gore-Tex"}
    tech_result JSONB,         -- [{name: "Gore-Tex", type: "membrane"}]
    kg_relations JSONB,        -- [{source, relation, target}]
    
    -- Trace (ContextUnit compatible)
    trace_id TEXT,             -- Links all enrichment steps
    tokens_used INT DEFAULT 0,
    cost_usd DECIMAL(10,6),
    
    -- Meta
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);
```

**Чому так:**
- Окремий статус для кожного enrichment елемента
- Можна оновити тільки description, залишити NER
- Повний trace по `trace_id` (= ContextUnit ID)

---

## 2. Pending per element — YES

```
Product #123:
  ✅ taxonomy_status = done
  ✅ ner_status = done
  🔄 params_status = processing
  ❌ tech_status = pending
  ❌ kg_status = pending
```

### Workflow

```python
# Gardener checks what's NOT done:
async def get_enrichment_tasks(limit: int = 50):
    return await db.execute("""
        SELECT * FROM enrichment_queue
        WHERE taxonomy_status = 'pending'
           OR ner_status = 'pending'
           OR params_status = 'pending'
           OR tech_status = 'pending'
           OR kg_status = 'pending'
        ORDER BY created_at
        LIMIT %s
    """, limit)
```

### Partial Enrichment

```python
# Only enrich what's needed:
async def enrich_product(product_id: str, tasks: List[str]):
    """
    tasks = ["taxonomy", "ner"]  # Skip params, tech, kg
    """
    if "taxonomy" in tasks:
        result = await classify_taxonomy(product)
        await update_status(product_id, "taxonomy", "done", result)
    
    if "ner" in tasks:
        result = await extract_ner(product)
        await update_status(product_id, "ner", "done", result)
    # etc.
```

---

## 3. Batch vs Single: Hybrid

### What works as BATCH

| Task | Batch? | Why |
|------|--------|-----|
| Taxonomy | ✅ Yes | Batch of 20-50 items, one LLM call |
| NER | ✅ Yes | Same, batch extraction |
| Parameters | ⚠️ Partial | Items with same category = batch |
| Technology | ❌ No | Depends on description length |
| Knowledge Graph | ✅ Yes | Bulk write to DB |

### Implementation

```python
# Batched LLM calls
async def classify_taxonomy_batch(items: List[Dict]) -> List[Result]:
    """
    One LLM call for 20-50 items.
    
    Prompt includes ALL items:
    [
        {"id": 1, "raw_category": "Куртки зимові"},
        {"id": 2, "raw_category": "Штани літні"},
        ...
    ]
    
    Response:
    [
        {"id": 1, "canonical": "outdoor.jackets.winter"},
        {"id": 2, "canonical": "outdoor.pants.summer"},
        ...
    ]
    """
    pass

# Non-batched (description too long)
async def extract_technologies_single(product: Dict) -> Result:
    """
    Each product separately — description may be 5000 chars.
    """
    pass
```

---

## 4. Role of Graph and Ontology

### During Processing

```
Graph (knowledge_edges, knowledge_nodes):
  - Store extracted technologies as nodes
  - Store relations: Product → USES → Technology
  
Ontology (ontology.json or DB):
  - Define WHAT relations are valid
  - Filter: only create USES, MADE_BY, HAS_FEATURE
  - NOT: random LLM-invented relations
```

### Example Flow

```
Input: Product "Куртка Arcteryx Beta AR Gore-Tex"

Step 1: NER
  → brand: "Arcteryx"
  → model: "Beta AR"

Step 2: Technology extraction
  → tech: "Gore-Tex" (type: membrane)

Step 3: Knowledge Graph Update
  Check ontology: Is "USES" a valid relation? ✅
  Create edges:
    - Product:123 --[USES]--> Technology:gore-tex
    - Product:123 --[MADE_BY]--> Brand:arcteryx
  
  Check if Target nodes exist:
    - Brand:arcteryx exists? If no → create node
    - Technology:gore-tex exists? If no → create node + trigger Lexicon
```

### ontology.json (simple)

```json
{
  "entity_types": ["product", "brand", "technology", "material", "category"],
  
  "relations": {
    "USES": {
      "source_types": ["product"],
      "target_types": ["technology", "material"]
    },
    "MADE_BY": {
      "source_types": ["product"],
      "target_types": ["brand"]
    },
    "HAS_FEATURE": {
      "source_types": ["product"],
      "target_types": ["feature"]
    },
    "IS_IN_CATEGORY": {
      "source_types": ["product"],
      "target_types": ["category"]
    }
  }
}
```

---

## 5. ContextUnit for Tracing

### What we want:

```python
enrichment_unit = ContextUnit(
    context_id=f"enrich:{product_id}:{timestamp}",
    category="enrichment",
    source="gardener",
    content={
        "product_id": product_id,
        "tasks": ["taxonomy", "ner", "params", "tech", "kg"]
    },
    metrics={
        "total_tokens": 1500,
        "total_cost_usd": 0.0023,
        "duration_ms": 3200,
        "llm_calls": 4
    },
    trace=[
        {"step": "taxonomy", "tokens": 200, "duration_ms": 400},
        {"step": "ner", "tokens": 300, "duration_ms": 500},
        {"step": "params", "tokens": 500, "duration_ms": 1000},
        {"step": "tech", "tokens": 500, "duration_ms": 1300}
    ]
)
```

### Implementation in LangGraph

```python
class GardenerState(TypedDict):
    # ... other fields ...
    
    # Trace
    trace_id: str                      # UUID for this enrichment run
    step_traces: List[Dict[str, Any]]  # Each node adds its trace
    total_tokens: int
    total_cost: float

async def classify_taxonomy_node(state: GardenerState) -> GardenerState:
    start = time.time()
    
    result = await llm.invoke(...)
    
    # Add trace
    state["step_traces"].append({
        "step": "taxonomy",
        "tokens": result.usage.total_tokens,
        "duration_ms": int((time.time() - start) * 1000),
        "items_processed": len(state["pending_items"]),
    })
    state["total_tokens"] += result.usage.total_tokens
    
    return state

async def finalize_node(state: GardenerState) -> GardenerState:
    # Create ContextUnit at the end
    unit = ContextUnit(
        context_id=state["trace_id"],
        category="enrichment",
        metrics={
            "total_tokens": state["total_tokens"],
            "step_traces": state["step_traces"]
        }
    )
    
    # Save to Brain for analytics
    await brain.save_context_unit(unit)
    
    return state
```

---

## 6. Cron Scheduling

### Trigger-based (Event-driven)

```
Harvester completes → Emits event → Router/Gardener runs
```

### Cron-based (Polling)

```
*/15 * * * * → Check enrichment_queue → Process pending items
```

### Where does Cron run?

**Option A: Worker (recommended)**
```python
# contextworker/cron/gardener_cron.py

async def gardener_cron_job():
    """
    Runs every 15 minutes.
    Checks for pending enrichment tasks.
    Calls Router to process.
    """
    # Check if there are pending items
    pending_count = await brain.count_pending_enrichments()
    
    if pending_count > 0:
        logger.info(f"Found {pending_count} pending enrichments")
        result = await router_client.invoke_gardener(batch_size=50)
        logger.info(f"Processed {result['processed']} items")
```

**Option B: Router itself**
```python
# contextrouter/cron.py
# Using APScheduler or similar

scheduler = AsyncIOScheduler()

@scheduler.scheduled_job('interval', minutes=15)
async def gardener_job():
    await invoke_gardener()
```

**Option C: External (Kubernetes CronJob, Celery Beat)**
```yaml
# k8s/cronjobs/gardener.yaml
apiVersion: batch/v1
kind: CronJob
spec:
  schedule: "*/15 * * * *"
  jobTemplate:
    spec:
      containers:
        - name: gardener
          command: ["python", "-m", "contextrouter.cli", "gardener", "run"]
```

### Recommendation

```
Hybrid approach:

1. Event-driven (primary):
   Harvester completes → Triggers Gardener immediately
   
2. Cron (fallback):
   Every 15 min → Check for items missed by events
   Worker or Router runs this check
```

---

## 7. Revised Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              HARVESTER (Worker)                             │
│  fetch_xml → parse → transform → save to Commerce.DealerProduct             │
│                                    │                                         │
│                                    ├──► Brain.enrichment_queue (pending)    │
│                                    │    (raw_name, raw_category, etc.)       │
│                                    │                                         │
│                                    └──► EMIT EVENT: "products.imported"      │
└─────────────────────────────────────────────────────────────────────────────┘
                                         │
                                         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              GARDENER (Router LangGraph)                     │
│                                                                              │
│  Trigger: Event OR Cron                                                      │
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  FOR EACH pending enrichment:                                        │    │
│  │                                                                      │    │
│  │  1. Check what tasks are pending (taxonomy? ner? params? tech? kg?)  │    │
│  │                                                                      │    │
│  │  2. BATCH where possible:                                            │    │
│  │     - taxonomy: batch 50 items                                       │    │
│  │     - ner: batch 50 items                                            │    │
│  │                                                                      │    │
│  │  3. SINGLE where needed:                                             │    │
│  │     - tech extraction: per item (long description)                   │    │
│  │                                                                      │    │
│  │  4. Update enrichment_queue statuses                                 │    │
│  │                                                                      │    │
│  │  5. Write results:                                                   │    │
│  │     - Commerce.DealerProduct (normalized fields)                     │    │
│  │     - Brain.knowledge_edges (relations)                              │    │
│  │     - Brain.knowledge_nodes (new entities)                           │    │
│  │                                                                      │    │
│  │  6. Save ContextUnit trace                                           │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Summary Answers

| Question | Answer |
|----------|--------|
| Harvester → куди? | Commerce DB (DealerProduct) + Brain (enrichment_queue) |
| Pending per element? | YES — окремий статус для taxonomy, ner, params, tech, kg |
| Batch vs single? | Hybrid — batch для taxonomy/ner, single для tech extraction |
| ContextUnit trace? | trace_id per enrichment run, step_traces[] з tokens/duration |
| Де cron? | Worker або Router, as fallback to events |
| Де graph/ontology? | Graph = Brain (nodes + edges). Ontology = validation rules |

---

## 8. Database Connection Simplification

### Brain + Commerce = Same DB

**Факт:** Brain і Commerce таблиці живуть в одній PostgreSQL БД.

```
# Single database with multiple schemas:
traverse
├── public/harvester_*        # Commerce tables (Django)
├── public/catalog_*          # Brain taxonomy tables
├── public/gardener_*         # Brain enrichment queue
├── public/knowledge_*        # Brain knowledge graph
└── public/alembic_version    # Brain migrations
```

### Worker Connection

```python
# contextworker/config.py

class WorkerConfig(BaseSettings):
    # Single DB URL for both Brain and Commerce
    database_url: str = Field(alias="DATABASE_URL")
    
    # No separate brain/commerce URLs needed!
```

### Router as Package (Credential Sharing)

**Якщо Router підключено як пакунок (не HTTP):**

```python
# Worker imports Router directly
from contextrouter.cortex.graphs import invoke_gardener

# Pass DB connection via context
result = await invoke_gardener(
    db_url=config.database_url,  # Same URL!
    batch_size=50
)
```

**Варіанти передачі credentials:**

```python
# Option A: Environment variables (shared)
# Both Worker and Router read DATABASE_URL from env

# Option B: Explicit passing
from contextrouter.cortex.tools.brain_client import BrainClient

# Worker creates client with its credentials
client = BrainClient(db_url=config.database_url)

# Passes to Router graph
result = await invoke_gardener(brain_client=client)

# Option C: DI container
# Worker sets up DI container, Router uses it
```

### Commerce → Router Connection

```python
# contextcommerce/services/router_client.py

class RouterClient:
    """
    Commerce calls Router for enrichment.
    
    Options:
    1. Import as package (same process, shared DB)
    2. gRPC call (separate process)
    3. HTTP call (separate service)
    """
    
    def __init__(self, mode: str = "package"):
        self.mode = mode
        
    async def enrich_products(self, product_ids: List[int]):
        if self.mode == "package":
            # Direct import (fastest, shared DB)
            from contextrouter.cortex.graphs import invoke_gardener
            return await invoke_gardener(product_ids=product_ids)
            
        elif self.mode == "grpc":
            # gRPC call
            async with grpc.aio.insecure_channel(ROUTER_URL) as channel:
                stub = RouterStub(channel)
                return await stub.InvokeGardener(request)
                
        elif self.mode == "http":
            # HTTP call
            async with httpx.AsyncClient() as client:
                return await client.post(f"{ROUTER_URL}/v1/gardener/run")
```

---

## 9. Knowledge Graph for Product Matching

### Question: Чи потрібен KG для матчінгу товарів?

**Відповідь: Так, але це Phase 2.**

### Current Matching (Phase 1 - simple)

```
DealerProduct (supplier) → Oscar Product (canonical)

Matching by:
1. SKU exact match
2. EAN barcode match
3. Name fuzzy match
```

### KG-Enhanced Matching (Phase 2)

```
DealerProduct → [USES] → Technology → [USED_BY] → Oscar Product

Example:
  Supplier: "Куртка мембрана Gore-Tex"
  Oscar:    "Arcteryx Beta AR Jacket"
  
  Without KG: Name match = 0.3 (low confidence)
  
  With KG:
    Supplier product → USES → Gore-Tex
    Oscar product → USES → Gore-Tex
    Match boost = +0.4
    
    Final confidence = 0.7 (medium)
```

### How KG Helps Matching

| Scenario | Without KG | With KG |
|----------|-----------|---------|
| Same tech, different names | Miss | Find via shared technology |
| Brand typos | Miss | Find via brand node (Arcteryx ↔ Arc'teryx) |
| Color variants | Miss | Find via color taxonomy |
| Size normalization | Miss | Find via size taxonomy |

### Matching Algorithm with KG

```python
async def find_matches_with_kg(dealer_product: DealerProduct) -> List[Candidate]:
    candidates = []
    
    # 1. Direct matching (SKU, EAN)
    if dealer_product.sku:
        exact = await find_by_sku(dealer_product.sku)
        if exact:
            return [Candidate(product=exact, confidence=1.0, source="sku")]
    
    # 2. Vector search in Brain
    embedding = await get_embedding(dealer_product.name)
    vector_results = await brain.vector_search(embedding, limit=10)
    
    # 3. KG-enhanced scoring
    # Get technologies from dealer product (already extracted by Gardener)
    dealer_techs = await brain.get_relations(
        source_id=f"dealer:{dealer_product.id}",
        relation="USES"
    )  # ["gore-tex", "vibram"]
    
    for result in vector_results:
        # Get technologies from Oscar product
        oscar_techs = await brain.get_relations(
            source_id=f"product:{result.product_id}",
            relation="USES"
        )
        
        # Calculate overlap
        tech_overlap = len(set(dealer_techs) & set(oscar_techs))
        
        # Boost score based on shared technologies
        boosted_score = result.score + (tech_overlap * 0.1)
        
        candidates.append(Candidate(
            product=result,
            confidence=boosted_score,
            shared_technologies=tech_overlap
        ))
    
    return sorted(candidates, key=lambda c: c.confidence, reverse=True)
```

### When to Implement

```
Phase 1 (Now):
  - Gardener extracts technologies
  - Gardener creates KG relations
  - Matcher uses SKU/EAN/name only

Phase 2 (After Gardener stable):
  - Matcher uses KG for scoring
  - Vector search + KG boost

Phase 3 (Optimization):
  - Precompute technology clusters
  - Fast lookup: "Gore-Tex products"
```

---

## 10. DealerProduct Status Workflow

### Updated Status Flow

```
raw → normalizing → normalized → enriching → enriched → 
  → pending_approval → approved → matched → pushed
```

### Status Meanings

| Status | Description | Action |
|--------|-------------|--------|
| `raw` | Just imported from supplier | - |
| `normalizing` | Gardener processing taxonomy | Auto |
| `normalized` | Taxonomy done | Auto |
| `enriching` | Gardener processing NER, params, tech | Auto |
| `enriched` | All enrichment done | Set to pending_approval |
| `pending_approval` | **Needs user review** | User reviews in UI |
| `approved` | User approved enrichment | Ready for matching |
| `matched` | Linked to Oscar product | Ready for push |
| `pushed` | Sent to catalog | Complete |
| `manual_review` | Needs human intervention | User action |
| `ignored` | Excluded from processing | User action |

### Approval Workflow

```python
# After enrichment completes:
async def finalize_enrichment(product_id: int):
    product = await DealerProduct.objects.aget(id=product_id)
    
    # Check all enrichments done
    if (product.enrichment_taxonomy == "done" and
        product.enrichment_ner == "done" and
        product.enrichment_params == "done"):
        
        # Set to pending approval
        product.status = "pending_approval"
        await product.asave()
        
        # Notify user (optional)
        await notify_ui(f"Product {product_id} ready for review")
```

### User Approval UI

```
/manage/products/pending_approval/

[✅] Куртка Beta AR - Arcteryx - Gore-Tex
     Category: outdoor.jackets.winter
     Color: Black
     Size: XL
     
     [Approve] [Edit] [Reject]

[❌] Штани M - Unknown brand
     Category: outdoor.pants (low confidence)
     
     [Edit] [Skip]
```

