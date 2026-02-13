---
title: Product Enrichment Pipeline - Complete Architecture
status: in-progress
created: 2025-01-26
---

# Product Enrichment Pipeline

## Overview

Повний процес збагачення товарів від raw import до rich product.

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Supplier   │ ──► │  Harvester  │ ──► │  Gardener   │ ──► │   Matcher   │
│   (XML/API) │     │  (Worker)   │     │  (Router)   │     │  (Router)   │
└─────────────┘     └─────────────┘     └─────────────┘     └─────────────┘
                          │                    │                    │
                          ▼                    ▼                    ▼
                    ┌───────────┐        ┌───────────┐        ┌───────────┐
                    │ Commerce  │        │   Brain   │        │  Oscar    │
                    │    DB     │        │    DB     │        │ Catalog   │
                    └───────────┘        └───────────┘        └───────────┘
```

---

## 🌱 Gardener: Повна зона відповідальності

### Input
- Raw product from Harvester (DealerProduct)
- Unprocessed items in `gardener_pending`

### Enrichment Tasks

| # | Task | Status | Description |
|---|------|--------|-------------|
| 1 | **Taxonomy Classification** | ✅ Done | category, color, size normalization |
| 2 | **NER Extraction** | ✅ Done | short_name, brand, model |
| 3 | **Parameters Extraction** | ✅ Done | Parse `params[]` to structured attributes |
| 4 | **Technology Extraction** | ✅ Done | Gore-Tex, Vibram, Primaloft from description |
| 5 | **Knowledge Graph Update** | ✅ Done | Create relations in Brain |
| 6 | **Description Analysis** | 📋 TODO | Extract key features, benefits |

### Detailed Responsibilities

#### 1. Taxonomy Classification (🔄 In Progress)
```
Input:  raw_category = "Куртки мужские зимние"
Output: canonical_category = "outdoor.clothing.jackets"
        gender = "men"
        season = "winter"
```

#### 2. NER Extraction (📋 TODO)
```
Input:  raw_name = "Куртка Arcteryx Beta AR Gore-Tex Pro Men's Black XL"

Output:
  short_name: "Куртка Beta AR"     # Ukrainian + model, no brand
  brand: "Arcteryx"
  model: "Beta AR"
  gender: "men"
  color: "Black"
  size: "XL"
```

**Rules for short_name:**
- Include product type in Ukrainian (Куртка, Штани, Рюкзак)
- Include model name
- Exclude brand (goes to separate field)
- Exclude size & color (separate fields)
- Max 50 characters

#### 3. Parameters Extraction (📋 TODO)
```
Input:  params = ["Матеріал: Gore-Tex Pro", "Вага: 450г", "Утеплювач: 850 Fill Power"]

Output:
  structured_params = {
    "material": "Gore-Tex Pro",
    "weight_grams": 450,
    "insulation": "850 Fill Power",
    "insulation_type": "down"
  }
```

**Schema per category:**
- Jackets: material, weight, insulation, waterproof_rating, breathability
- Backpacks: volume_liters, weight, material, frame_type
- Footwear: material, weight, sole_type, waterproof

#### 4. Technology Extraction (📋 TODO)
```
Input:  description = "Куртка з мембраною Gore-Tex Pro та підкладкою Primaloft..."

Output:
  technologies = [
    {"name": "Gore-Tex Pro", "type": "membrane", "canonical_id": "gore-tex-pro"},
    {"name": "Primaloft", "type": "insulation", "canonical_id": "primaloft"}
  ]
```

**Known technologies (seed list):**
- Membranes: Gore-Tex, eVent, Pertex, DryVent, OutDry
- Insulation: Primaloft, Thinsulate, Coreloft, Down
- Soles: Vibram, Continental, Contagrip
- Fabrics: Cordura, Dyneema, Ripstop

#### 5. Knowledge Graph Update (📋 TODO)
```
# After extracting technologies, create relations:

Product:SKU123 --[USES]--> Technology:gore-tex-pro
Product:SKU123 --[MADE_BY]--> Brand:arcteryx
Technology:gore-tex-pro --[IS_A]--> Concept:waterproof-membrane
Brand:arcteryx --[ORIGIN]--> Country:canada
```

**How Knowledge Graph is Used:**

1. **RAG Retrieval** - When user asks about Gore-Tex, find all products USES Gore-Tex
2. **Similar Products** - Products with same technologies
3. **Smart Filters** - Filter by technology, not just keyword
4. **Content Generation** - Pull facts from knowledge_nodes for descriptions

#### 6. Description Analysis (📋 TODO)
```
Input: Full product description (HTML/text)

Output:
  features = ["Waterproof", "Breathable", "Lightweight"]
  benefits = ["Keeps you dry in rain", "Comfortable for hiking"]
  use_cases = ["Hiking", "Mountaineering", "Skiing"]
  care_instructions = "Machine wash cold"
```

---

## 🔄 Gardener LangGraph (Updated)

```python
class GardenerState(TypedDict):
    # Input
    pending_items: List[PendingItem]
    products_to_enrich: List[Product]
    
    # Enrichment outputs
    taxonomy_results: List[TaxonomyResult]
    ner_results: List[NERResult]
    params_extracted: List[ParamsResult]
    technologies_found: List[TechnologyResult]
    kg_relations: List[Relation]
    
    # Metrics
    tokens_used: int
    duration_ms: int

# Graph flow
START
  │
  ├── fetch_pending          # Get items from queue
  │
  ├── fetch_products         # Get full product data from Commerce
  │
  ├── [PARALLEL]
  │   ├── classify_taxonomy  # Category, color, size
  │   ├── extract_ner        # short_name, brand, model
  │   └── extract_params     # Structured parameters
  │
  ├── extract_technologies   # Depends on description
  │
  ├── update_knowledge_graph # Write relations to Brain
  │
  └── write_results          # Update Commerce + Brain
  │
END
```

---

## 🚜 Harvester Migration: Commerce → Worker

### Current State (Commerce Django)
```
contextcommerce/src/harvester/
├── management/commands/
│   └── harvester_run.py    # Django management command
├── adapters/
│   └── horoshop.py         # Supplier-specific parsers
├── services/
│   └── transformer.py      # Data normalization
└── models.py               # DealerProduct model
```

### Target State (Worker + Commerce)

```
contextworker/
├── agents/
│   └── harvester.py        # NEW: LangGraph or Temporal workflow
├── adapters/
│   └── ...                 # MOVE from Commerce
└── config.py

contextcommerce/
├── src/harvester/
│   ├── models.py           # KEEP: DealerProduct model
│   ├── services/
│   │   └── transformer.py  # KEEP: Normalization logic
│   └── api/
│       └── triggers.py     # NEW: API to trigger harvester
```

### Migration Steps

#### Phase 1: Keep adapters in Commerce (simpler)
```python
# Worker calls Commerce API to run harvester
# contextworker/agents/harvester.py

class HarvesterAgent:
    async def run(self, supplier: str):
        # 1. Call Commerce to fetch and transform
        async with httpx.AsyncClient() as client:
            result = await client.post(
                f"{COMMERCE_URL}/api/harvester/run",
                json={"supplier": supplier}
            )
        
        # 2. Trigger Gardener for enrichment
        from contextrouter import invoke_gardener
        await invoke_gardener()
        
        return result.json()
```

#### Phase 2: Move adapters to Worker (full separation)
```python
# contextworker/adapters/horoshop.py
# Full XML/API parsing logic

# contextworker/agents/harvester.py
class HarvesterGraph:
    nodes = [
        "fetch_xml",       # Download from supplier
        "parse_products",  # Parse XML/JSON
        "transform",       # Normalize data
        "save_to_db",      # Write to Commerce DB
        "trigger_gardener" # Start enrichment
    ]
```

### Why Move to Worker?

| Aspect | In Commerce (current) | In Worker (target) |
|--------|----------------------|-------------------|
| Execution | Sync, blocks Django | Async, background |
| Scheduling | Cron + management cmd | Temporal/Celery |
| Scaling | Limited by Django | Horizontal scale |
| Monitoring | Django logs | Worker observability |
| Retry logic | Manual | Built-in |

---

## ❌ What to DELETE After Migration

### Remove from ContextWorker (old Gardener)
```bash
# After Router version is stable:
rm contextworker/src/contextworker/agents/gardener.py
# Keep only HarvesterAgent
```

### Remove from Commerce
```bash
# After Worker has Harvester:
# Nothing to remove - keep models and transformer
# Only remove management command:
rm contextcommerce/src/harvester/management/commands/harvester_run.py
```

### Remove from Plans
```bash
# Archive old docs:
mv plans/commerce/taxonomy-handoff.md plans/archive/
# langgraph-agents.md becomes the source of truth
```

---

## 📋 Next Steps (Ordered)

### ✅ COMPLETED

1. **[x] Gardener LangGraph** — Full implementation in `cortex/graphs/gardener.py` (753 lines)
2. **[x] Taxonomy Classification Node** — `classify_taxonomy_node`
3. **[x] NER Extraction Node** — `extract_ner_node`
4. **[x] Parameters Extraction Node** — `extract_params_node`
5. **[x] Technology Extraction Node** — `extract_tech_node`
6. **[x] KG Relations** — `create_kg_relation` writes to `knowledge_edges`
7. **[x] DealerProduct.enrichment field** — Single JSON field for all enrichment status
8. **[x] Harvester to Worker** — `contextworker/harvester/` orchestrator, scheduler, suppliers

### 📋 TODO (Next Steps)

1. **[ ] Matcher Agent**
   - Implement vector search node
   - Confidence scoring
   - Auto-link or queue for review

2. **[ ] Lexicon Agent**
   - Perplexity integration
   - Wagtail draft pages

3. **[ ] Description Analysis**
   - Extract key features, benefits
   - Use cases detection

---

## 🖼️ Full Picture: Product Data Flow

```
                        ┌──────────────────────────────────────────────────────┐
                        │                    HARVESTER (Worker)                 │
                        │  fetch_xml → parse → transform → save DealerProduct  │
                        └───────────────────────────┬──────────────────────────┘
                                                    │
                                                    ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│                              GARDENER (Router LangGraph)                          │
│                                                                                  │
│  ┌─────────────┐   ┌─────────────┐   ┌─────────────┐   ┌─────────────┐          │
│  │  Taxonomy   │   │    NER      │   │   Params    │   │ Technology  │          │
│  │  classify   │   │  extract    │   │  extract    │   │  extract    │          │
│  └──────┬──────┘   └──────┬──────┘   └──────┬──────┘   └──────┬──────┘          │
│         │                 │                 │                 │                 │
│         ▼                 ▼                 ▼                 ▼                  │
│  ┌─────────────────────────────────────────────────────────────────────┐        │
│  │                    UPDATE KNOWLEDGE GRAPH                            │        │
│  │   Product → USES → Technology    Product → MADE_BY → Brand          │        │
│  └─────────────────────────────────────────────────────────────────────┘        │
└──────────────────────────────────────────────────────────────────────────────────┘
                                                    │
                    ┌───────────────────────────────┼───────────────────────────────┐
                    │                               │                               │
                    ▼                               ▼                               ▼
            ┌───────────────┐               ┌───────────────┐               ┌───────────────┐
            │  COMMERCE DB  │               │   BRAIN DB    │               │    MATCHER    │
            │               │               │               │               │   (Router)    │
            │ DealerProduct │               │ knowledge_    │               │               │
            │ + normalized  │               │ edges/nodes   │               │ Link to Oscar │
            │   attributes  │               │ taxonomy      │               │   Catalog     │
            └───────────────┘               └───────────────┘               └───────────────┘
```

---

## ❓ Q&A

**Q: Всі enrichment tasks - це Gardener?**
A: Так, Gardener = The Ontologist. Все що стосується структурування даних про продукт і оновлення Knowledge Graph.

**Q: Як Knowledge Graph використовується?**
A: 
1. RAG в чатботі ("покажи всі товари з Gore-Tex")
2. Similar products (same technologies)
3. Smart filters в каталозі
4. Content generation для описів

**Q: Коли видаляти старий код?**
A: Після того як новий E2E flow працює повністю:
1. Harvester triggers Gardener ✓
2. All enrichment tasks complete ✓
3. Products matched to Oscar ✓
4. Knowledge Graph populated ✓
