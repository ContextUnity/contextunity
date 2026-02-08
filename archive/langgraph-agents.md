---
title: LangGraph Agents Architecture
status: in-progress
created: 2025-01-26
---

# Commerce Agents as LangGraph Subgraphs

## Overview

Перенесення агентів з ContextWorker в ContextRouter як LangGraph subgraphs.

**Переваги:**
- Централізований LLM gateway (Langfuse tracking)
- Direct DB access (no Worker middle-man)
- Agent tools = LangGraph nodes
- Unified observability

## Agent Architecture

```
ContextRouter/cortex/
├── graphs/
│   ├── brain.py              # Main chat graph (existing)
│   ├── commerce_agents.py    # NEW: Agent orchestration
│   ├── gardener.py           # NEW: Taxonomy agent
│   ├── matcher.py            # NEW: Product matching agent
│   ├── lexicon.py            # NEW: Content research agent
│   └── overlord.py           # NEW: Supervisor agent
├── nodes/
│   ├── gardener/
│   │   ├── fetch_pending.py
│   │   ├── enrich_products.py
│   │   ├── classify_taxonomy.py
│   │   ├── extract_ner.py     # NER: short_name, brand, model
│   │   └── write_proposals.py
│   ├── matcher/
│   │   ├── analyze_raw.py
│   │   ├── search_canonical.py
│   │   └── link_or_queue.py
│   └── lexicon/
│       ├── detect_missing.py
│       ├── research_web.py
│       └── draft_content.py
└── tools/
    ├── brain_client.py        # gRPC/direct to Brain DB
    └── commerce_client.py     # gRPC/direct to Commerce DB
```

---

## 1. Gardener Agent (The Ontologist)

### Purpose
- Taxonomy classification (category, color, size)
- NER extraction (short_name, brand, model)
- Knowledge Graph updates

### LangGraph StateGraph

```python
class GardenerState(TypedDict):
    pending_items: List[PendingItem]
    enriched_items: List[EnrichedItem]
    classifications: List[Classification]
    ner_results: List[NERResult]
    proposals: List[Proposal]
    metrics: Dict[str, Any]

gardener_graph = StateGraph(GardenerState)

# Nodes
gardener_graph.add_node("fetch_pending", fetch_pending_node)
gardener_graph.add_node("enrich", enrich_with_products_node)
gardener_graph.add_node("classify", classify_taxonomy_node)  # LLM
gardener_graph.add_node("extract_ner", extract_ner_node)     # LLM
gardener_graph.add_node("write_proposals", write_proposals_node)

# Edges
gardener_graph.add_edge(START, "fetch_pending")
gardener_graph.add_edge("fetch_pending", "enrich")
gardener_graph.add_edge("enrich", "classify")
gardener_graph.add_edge("classify", "extract_ner")
gardener_graph.add_edge("extract_ner", "write_proposals")
gardener_graph.add_edge("write_proposals", END)
```

### NER Extraction (short_name, brand, model)

**Input:** "Куртка Arcteryx Beta AR Gore-Tex Pro Men's Black XL"

**Output:**
```json
{
  "short_name": "Куртка Beta AR",
  "brand": "Arcteryx",
  "model": "Beta AR",
  "material": "Gore-Tex Pro",
  "gender": "Men",
  "color": "Black",
  "size": "XL"
}
```

**Prompt:**
```
Extract product attributes from the raw name.
Return JSON with: short_name, brand, model, material, gender, color, size.
If not found, use null.
```

### API

```python
# Invoke directly
from contextrouter import invoke_gardener

result = await invoke_gardener(
    batch_size=50,
    parallel_batches=2
)
# Returns: {"processed": 100, "tokens": 5000, "duration_ms": 3500}
```

---

## 2. Matcher Agent (The Linker)

### Purpose
- Connect raw supplier products to canonical products
- Auto-link (100% confidence) or queue for review

### StateGraph

```python
class MatcherState(TypedDict):
    raw_products: List[RawProduct]
    candidates: List[CandidateMatch]
    confident_links: List[Link]
    unmatched: List[UnmatchedItem]

matcher_graph = StateGraph(MatcherState)

# Nodes
matcher_graph.add_node("fetch_unmatched", fetch_unmatched_node)
matcher_graph.add_node("analyze", analyze_raw_node)           # Vectorize, NER
matcher_graph.add_node("search_canonical", search_canonical_node)  # Brain vector search
matcher_graph.add_node("score_candidates", score_candidates_node)  # LLM ranking
matcher_graph.add_node("link_or_queue", link_or_queue_node)

# Conditional routing
def should_link(state):
    if state["confident_links"]:
        return "link"
    return "queue"

matcher_graph.add_conditional_edges("score_candidates", should_link, {
    "link": "auto_link",
    "queue": "add_to_queue"
})
```

---

## 3. Lexicon Agent (The Researcher)

### Purpose
- Find new brands/technologies without descriptions
- Research via web (Perplexity)
- Draft Wagtail content pages

### StateGraph

```python
class LexiconState(TypedDict):
    missing_entities: List[Entity]    # Brands, technologies, materials
    research_results: List[Research]
    drafted_pages: List[DraftPage]

lexicon_graph = StateGraph(LexiconState)

# Nodes
lexicon_graph.add_node("detect_missing", detect_missing_node)
lexicon_graph.add_node("research", research_web_node)         # Perplexity API
lexicon_graph.add_node("draft_content", draft_content_node)   # LLM
lexicon_graph.add_node("create_draft", create_wagtail_draft_node)
```

---

## 4. Overlord Agent (The Supervisor)

### Purpose
- Route user intents in PIM Chat
- Orchestrate multi-agent workflows

### StateGraph

```python
class OverlordState(TypedDict):
    user_message: str
    intent: str
    target_agent: str
    sub_task_result: Any

def route_to_agent(state):
    intent = state["intent"]
    if intent == "import_products":
        return "trigger_harvester"
    if intent == "sync_channel":
        return "trigger_channel_sync"
    if intent == "match_products":
        return "invoke_matcher"
    return "chat_response"

overlord_graph = StateGraph(OverlordState)
overlord_graph.add_node("detect_intent", detect_intent_node)
overlord_graph.add_conditional_edges("detect_intent", route_to_agent, {...})
```

---

## 5. Mutator Agent (The Editor)

### Purpose
- Real-time PIM editor assistant
- HTMX field updates

### Integration
Lives in Commerce Django app (not Router):
```python
# src/agents/mutator.py
class MutatorAgent:
    async def handle_message(self, product_id: int, message: str):
        # 1. Get current form state
        # 2. Call Router for LLM response
        # 3. Return HTMX OOB swaps
```

---

## Ontology vs Taxonomy

### Question: Чи реалізована онтологія як частина таксономії?

**Відповідь: Частково.**

### Current State

**Taxonomy** (catalog_taxonomy in Brain):
```sql
-- Hierarchical classification
tenant_id, domain, name, path (ltree), keywords[], embedding
```
- ✅ Hierarchical paths: `outdoor.clothing.jackets`
- ✅ Domains: category, color, size
- ✅ Keywords for matching
- ✅ Embeddings for vector search
- ❌ No relationship types (USES, MADE_BY)
- ❌ No entity types beyond domains

**Router Ontology** (cortex/ontology.json):
```json
{
  "runtime_fact_labels": ["CAUSES", "REQUIRES", "ENABLES"]
}
```
- ✅ Used in RAG pipeline for graph facts
- ✅ Filters relations for runtime context
- ❌ Not integrated with Commerce

### What's Missing for Commerce

1. **Ontology Relations Table** (not yet created):
   - Product → USES → Technology (Gore-Tex)
   - Product → MADE_BY → Brand (Arcteryx)
   - Technology → REQUIRES → Material (ePTFE)

2. **Entity Nodes** (partially in knowledge_nodes):
   - Brands should be nodes with embeddings
   - Technologies should be nodes
   - Currently: products reference brands by name, not ID

### Proposal: Extend Brain Schema

```sql
-- Option A: Add to knowledge_edges (existing)
-- Use source_type/target_type for entity filtering
INSERT INTO knowledge_edges (source_id, target_id, relation, metadata)
VALUES ('product:sku123', 'technology:gore-tex', 'USES', '{"confidence": 0.95}');

-- Option B: New ontology_relations table (cleaner)
CREATE TABLE ontology_relations (
    id SERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    source_type VARCHAR(50),      -- 'product', 'brand', 'technology'
    source_id TEXT,
    relation VARCHAR(50),          -- 'USES', 'MADE_BY', 'COMPATIBLE_WITH'
    target_type VARCHAR(50),
    target_id TEXT,
    confidence FLOAT DEFAULT 1.0,
    created_by VARCHAR(50),        -- 'gardener', 'human'
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### Gardener Ontology Skills

Current Gardener + ontology:

```python
# In classify_taxonomy_node, also extract relations:
{
    "item": "product:sku123",
    "relations": [
        {"type": "USES", "target": "technology:gore-tex"},
        {"type": "MADE_BY", "target": "brand:arcteryx"},
    ]
}
```

This would be written to `ontology_relations` or `knowledge_edges`.

---

## Worker Role

### What Worker SHOULD do:

1. **Harvester** - Long-running import jobs
   - Fetch XML/JSON from suppliers
   - Parse and normalize
   - Save to Commerce DB
   - Trigger Gardener via event

2. **Image Sync** - CDN upload batches
3. **Channel Push** - Export to Horoshop, etc.

### What Worker should NOT do:
- LLM calls (Router handles)
- Brain writes (Router handles)

---

## Migration Path

### Phase 1: Gardener in Router ✅ COMPLETED
- [x] Create `cortex/graphs/gardener.py` (753 lines)
- [x] Create nodes: classify_taxonomy, extract_ner, extract_params, extract_tech
- [x] DBClient for Commerce DB access
- [x] KG relations creator
- [ ] Expose `/v1/gardener/run` endpoint

### Phase 2: Matcher in Router 📋 TODO
- [ ] Create matcher graph
- [ ] Vector search integration
- [ ] Confidence scoring

### Phase 3: Lexicon in Router 📋 TODO
- [ ] Perplexity integration
- [ ] Wagtail draft creation

### Phase 4: Worker for Harvester ✅ COMPLETED
- [x] Orchestrator in `contextworker/harvester/`
- [x] Scheduler with APScheduler
- [x] Supplier configs migrated
- [x] CLI commands (`mise tasks`)
