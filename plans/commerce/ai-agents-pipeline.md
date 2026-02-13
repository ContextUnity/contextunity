# AI Agents & Enrichment Pipeline

> Консолідовано з: `langgraph-agents.md`, `product-enrichment-pipeline.md`
> Оновлено: 2026-02-08

## Overview

AI агенти реалізовані як LangGraph subgraphs в ContextRouter. Harvester canonical в `contextcommerce/src/harvester/`.

```
Supplier → Harvester → Gardener → Matcher → Oscar Product
  (XML/API)  (Commerce)   (Router)   (Router)   (Catalogue)
```

---

## 1. Gardener Agent (The Ontologist) ✅ Core Done

**Location:** `contextrouter/cortex/graphs/gardener.py` (753 lines)

**Purpose:** Taxonomy classification, NER, parameter extraction, KG updates.

### Enrichment Tasks

| Task | Status | Node |
|------|--------|------|
| Taxonomy Classification | ✅ | `classify_taxonomy_node` |
| NER Extraction | ✅ | `extract_ner_node` |
| Parameters Extraction | ✅ | `extract_params_node` |
| Technology Extraction | ✅ | `extract_tech_node` |
| Knowledge Graph Relations | ✅ | `create_kg_relation` |
| Description Analysis | 📋 TODO | — |

### Graph Flow

```
START → fetch_pending → fetch_products → [PARALLEL: classify, NER, params]
  → extract_technologies → update_knowledge_graph → write_results → END
```

### NER Output Example

```
Input:  "Куртка Arcteryx Beta AR Gore-Tex Pro Men's Black XL"
Output: { short_name: "Куртка Beta AR", brand: "Arcteryx", model: "Beta AR",
          material: "Gore-Tex Pro", gender: "Men", color: "Black", size: "XL" }
```

### TODO
- [ ] E2E test: enqueue → classify → enrich → verify DB
- [ ] Verify ContextBrain embedding writes
- [ ] Expose `/v1/gardener/run` endpoint
- [ ] Description analysis (features, benefits, use cases)

---

## 2. Matcher Agent (The Linker) 📋 TODO

**Purpose:** Link DealerProduct → Oscar Product (50k → 9k).

### Strategy (Multi-Factor)

Priority order: brand → model → product_type → variant → color → gender

### Approaches

**Rule-based (Phase 1):**
- SKU exact match → confidence 1.0
- Brand + model → 0.9
- Brand + product_type + size → 0.8

**RLM Deep Matching (Phase 2):**
- See `rlm-deep-product-matching.md` for full spec
- RLM indexes site products, iterates supplier products programmatically
- Sub-LLM calls for semantic disambiguation
- Expected: 85%+ auto-match rate, <2% false positives

### Graph

```python
MatcherState: raw_products, candidates, confident_links, unmatched

START → fetch_unmatched → analyze → search_canonical → score_candidates
  → [confident? → auto_link | → add_to_queue] → END
```

### TODO
- [ ] Implement basic rule-based matcher
- [ ] Vector search via ContextBrain
- [ ] Confidence scoring
- [ ] Human review queue integration
- [ ] Test with real data (1k sample first)

---

## 3. Lexicon Agent (The Researcher) 📋 TODO

**Purpose:** Research brands/technologies via web, draft Wiki content.

### Graph

```
START → detect_missing → research_web (Perplexity) → draft_content (LLM)
  → create_wagtail_draft → END
```

### TODO
- [ ] Perplexity API integration
- [ ] Wagtail draft page creation
- [ ] Trigger on new brands/technologies detected

---

## 4. Overlord Agent (The Supervisor) 📋 Deferred

**Purpose:** Route user intents in PIM Chat, orchestrate multi-agent workflows.

Deferred until Matcher + Lexicon are implemented.

---

## 5. Mutator Agent (The Editor) 📋 Deferred

**Purpose:** Real-time PIM editor assistant with HTMX field updates.

Lives in Commerce Django app. Deferred until Admin Copilot Phase 2.

---

## Worker Role

### Worker DOES:
- Harvester — long-running import jobs
- Image Sync — CDN upload batches
- Channel Push — export to Horoshop

### Worker does NOT:
- LLM calls (Router handles)
- Brain writes (Router handles)

---

## Knowledge Graph Usage

```
Product:SKU123 --[USES]--> Technology:gore-tex-pro
Product:SKU123 --[MADE_BY]--> Brand:arcteryx
Technology:gore-tex-pro --[IS_A]--> Concept:waterproof-membrane
```

**Used for:** RAG retrieval, similar products, smart filters, content generation.

---

## Implementation Status

| Phase | Status |
|-------|--------|
| Gardener in Router | ✅ Done (753 lines) |
| Harvester in Commerce | ✅ Done (Django app) |
| Matcher | 📋 TODO (P0) |
| Lexicon | 📋 TODO (P2) |
| Overlord | 📋 Deferred |
| Temporal workflows | 📋 TODO |
