---
title: RLM Deep Product Matching (Recursive Language Models)
status: planned
created: 2026-01-28
updated: 2026-01-28
priority: HIGH
---

# RLM Deep Product Matching

## Executive Summary

Integrate **Recursive Language Models (RLM)** for deep bulk matching of 50k+ supplier products to 10k site catalog products. RLM enables processing massive datasets as Python variables, where the LLM can programmatically iterate, filter, and compare products—avoiding context degradation.

**Key Insight:** GPT-5-mini with RLM outperforms GPT-5 on long-context tasks while being cheaper per query.

**Reference:** 
- Paper: https://arxiv.org/abs/2512.24601
- Library: https://github.com/alexzhang13/rlm

---

## Problem Statement

### Current Matching Limitations

| Metric | Current State | Challenge |
|--------|---------------|-----------|
| Supplier Products | ~50,000 | Too large for single LLM context |
| Site Products | ~10,000 | Need efficient candidate retrieval |
| Match Rate | ~60% auto-match | Low-confidence items languish |
| Context Degradation | Severe | LLM quality drops with large batches |

### Why Standard LLM Approaches Fail

1. **Context Window Limits**: Even 1M-token models suffer "context rot"
2. **Batch Size Trade-offs**: Small batches = slow; Large batches = poor quality
3. **Semantic Matching Complexity**: Products have different names, SKUs, variants
4. **N×M Comparison Problem**: 50k × 10k = 500M potential pairs to evaluate

---

## Available Taxonomy & Ontology Assets

### 1. Taxonomy Domains (catalog_taxonomy)

The Brain stores taxonomy in **three domains** — all useful for matching:

```sql
-- Note: Both singular and plural forms are supported for compatibility
CREATE TABLE catalog_taxonomy (
    domain TEXT CHECK (domain IN (
        'category', 'categories',
        'color', 'colors', 
        'size', 'sizes',
        'gender', 'genders'
    )),
    path LTREE NOT NULL,  -- hierarchical path
    keywords TEXT[] NOT NULL DEFAULT '{}',
    embedding VECTOR(1536) NULL,  -- for semantic search
);
```

| Domain | Purpose | Examples |
|--------|---------|----------|
| `categories` | Product hierarchy | `outdoor.jackets.winter`, `outdoor.footwear.hiking` |
| `colors` | Normalized colors | `navy`, `black`, `red`, `forest-green` |
| `sizes` | Normalized sizes | `XS`, `S`, `M`, `L`, `XL`, `42`, `44-46` |
| `genders` | Target gender | `male`, `female`, `unisex`, `kids` |

> **Note:** Production data uses plural forms (`categories`, `colors`, `sizes`). Code should handle both.

**Usage in RLM:** Load all three domains as indexed variables for O(1) lookups.

### 2. Ontology (Entity Types & Relations)

**Entity Types** (`ontology/entity_types.json`):

| Type | Description | ID Format |
|------|-------------|-----------|
| `product` | Physical product | `product:{dealer_id}:{sku}` |
| `brand` | Manufacturer | `brand:{slug}` |
| `technology` | Tech/material (Gore-Tex, Vibram) | `technology:{slug}` |
| `material` | Raw material (nylon, polyester) | `material:{slug}` |
| `category` | Taxonomy category | `category:{path}` |
| `color` | Normalized color | `color:{slug}` |
| `size` | Normalized size | `size:{value}` |
| `gender` | Target gender | `gender:{value}` |
| `feature` | Product feature (waterproof) | `feature:{slug}` |
| `concept` | Abstract concept (membrane) | `concept:{slug}` |

**Relations** (`ontology/relations.json`):

| Relation | Source → Target | Description |
|----------|-----------------|-------------|
| `USES` | product → technology, material | Product uses this tech |
| `MADE_BY` | product → brand | Manufacturer |
| `HAS_FEATURE` | product → feature | Has this feature |
| `IS_IN_CATEGORY` | product → category | Belongs to category |
| `HAS_COLOR` | product → color | Product color |
| `HAS_SIZE` | product → size | Available size |
| `FOR_GENDER` | product → gender | Target gender |
| `IS_A` | technology → concept | "Gore-Tex IS_A membrane" |
| `COMPATIBLE_WITH` | product → product | Products that work together |

### 3. Knowledge Graph (knowledge_edges)

Existing KG edges can boost matching by **brand**, **color**, **gender**:

```sql
-- Find all products by same brand (key for matching!)
SELECT e1.source_id AS supplier_product, e2.source_id AS site_product
FROM knowledge_edges e1
JOIN knowledge_edges e2 ON e1.target_id = e2.target_id
WHERE e1.relation = 'MADE_BY' AND e2.relation = 'MADE_BY';

-- Find products with matching color
SELECT source_id FROM knowledge_edges 
WHERE relation = 'HAS_COLOR' AND target_id = 'color:black';

-- Find products for same gender
SELECT source_id FROM knowledge_edges 
WHERE relation = 'FOR_GENDER' AND target_id = 'gender:male';
```

**RLM matching factors (priority order):**
1. **brand** — найважливіший, обов'язковий для match
2. **model** — специфічна модель всередині бренду
3. **product_type** — тип товару (Куртка, Кросівки)
4. **variant** — варіант/розмір
5. **color** — колір
6. **gender** — male/female/unisex/kids

---

## Enhanced Matching Strategy

### Multi-Factor Decomposition (Expanded)

Based on available project assets, we extract these factors:

```python
# Full factor extraction for MATCHING (done by RLM in REPL)
factors = {
    # === IDENTITY ===
    "sku_raw": "ARC-BETA-AR-BLK-XL",      # Original supplier SKU
    "sku_normalized": "arcbetaarblkxl",    # Cleaned for comparison
    
    # === NAMING (Priority!) ===
    "product_type": "Куртка",              # Product type BEFORE brand
    "brand": "arcteryx",                   # Normalized brand
    "model": "beta-ar",                    # Model identifier
    "full_name_tokens": ["куртка", "beta", "ar", "чоловіча"],
    
    # === ATTRIBUTES ===
    "color": "black",                      # Normalized color
    "size": "XL",                          # Normalized size (or variant)
    "gender": "male",                      # male/female/unisex/kids
    
    # === SKU-PARSED ===
    "sku_size": "XL",                      # Parsed from SKU: ...-XL
    "sku_color": "BLACK",                    # Parsed from SKU: ...-BLK-...
}
```

### SKU Parsing for Size/Color

Many suppliers encode size and color in SKU/article:

```python
# Common patterns in supplier SKUs
def parse_sku_attributes(sku: str) -> dict:
    """
    Extract size/color from SKU like:
    - ARC-BETA-AR-BLK-XL → color=BLK, size=XL
    - PATAGONIA-NANO-PUFF-M-RED → size=M, color=RED
    - MNT-12345-42-NAVY → size=42, color=NAVY
    """
    patterns = {
        'size': r'\b(XXS|XS|S|M|L|XL|XXL|XXXL|\d{2})\b',
        'color': r'\b(BLK|BLACK|WHT|WHITE|RED|BLU|BLUE|GRN|GREEN|NAVY|GRY|GRAY|GREY)\b',
    }
    
    sku_upper = sku.upper()
    result = {}
    
    for key, pattern in patterns.items():
        match = re.search(pattern, sku_upper)
        if match:
            result[f'sku_{key}'] = match.group()
    
    return result

# Example usage in RLM:
# RLM writes code like this in REPL:
for supplier in supplier_products:
    sku_attrs = parse_sku_attributes(supplier['sku'])
    if sku_attrs.get('sku_size'):
        supplier['factors']['size'] = sku_attrs['sku_size']
```

**Benefit:** Even if supplier doesn't explicitly provide size/color fields, we can extract from SKU.

### Short Name (Product Type) Normalization

Product names often follow pattern: **"{short_name} {brand} {model}"**

```python
# Examples:
# "Куртка Arcteryx Beta AR Gore-Tex Pro" → short_name = "Куртка"
# "Термобілизна Icebreaker 200 Oasis" → short_name = "Термобілизна"
# "Кросівки Salomon X Ultra 4" → short_name = "Кросівки"
# "Пральний порошок Granger's" → short_name = "Пральний порошок"

def extract_short_name(product_name: str, known_types: list) -> str | None:
    """
    Extract product type from the beginning of name.
    
    known_types loaded from taxonomy domain='product_type' or NER knowledge.
    """
    name_lower = product_name.lower().strip()
    
    # Check against known product types
    for ptype in known_types:
        if name_lower.startswith(ptype.lower()):
            return ptype
    
    # Fallback: first word before brand
    return None
```

**Recommendation:** YES, normalize short_name — it's highly valuable because:
1. Provides immediate product type classification
2. Reduces false matches ("Куртка X" won't match "Рюкзак X")
3. Enables better semantic grouping

**Implementation:** Add to NER extraction prompt as `product_type` field.

### NER Integration

The Gardener's NER extraction (`ner_extraction.txt`) already extracts:

| Field | Source | Used for Matching |
|-------|--------|------------------|
| `product_type` | NER prompt | Category filtering, short_name |
| `brand` | NER prompt | Brand matching |
| `model` | NER prompt | Model matching |
| `technologies[]` | NER prompt | Tech-based KG matching |

**Enhanced NER Prompt for Matching:**

```txt
Extract product attributes from the product name.

Return JSON array:
[
  {
    "id": <product_id>,
    "short_name": "<product_category_name>",   # Куртка, Кросівки, Термобілизна
    "brand": "<brand_name>",
    "model": "<model_name>",
    "technologies": ["<tech1>", "<tech2>"],
    "size_from_name": "<if_present>",          # NEW: Size mentioned in name
    "color_from_name": "<if_present>"          # NEW: Color mentioned in name
  }
]
```

**Loading NER Results for RLM:**

```python
# In RLM variables:
ner_results = load_ner_results_from_brain(tenant_id)
# { product_id: { brand, model, technologies, short_name } }

# RLM can use this for validation:
if supplier['brand'] != ner_results[supplier_id]['brand']:
    # NER-extracted brand takes precedence
    supplier['brand'] = ner_results[supplier_id]['brand']
```

---

## Canonical Product Output

### Match + Canonical: Together or Separate?

**Question:** Should RLM return both match AND canonical product record?

**Recommendation:** **SEPARATE WORKFLOWS**

| Aspect | Together | Separate (Recommended) |
|--------|----------|------------------------|
| Complexity | High — one giant prompt | Lower — focused prompts |
| Reusability | None | Canonical can be reused |
| Debugging | Hard | Easy to trace each step |
| Cost | Single expensive call | Two cheaper calls |
| Failure isolation | All or nothing | One can fail, other succeeds |

**Workflow Design:**

```
Weekly Bulk Match (RLM)
├── Input: 50k supplier products
├── Output: List of (supplier_id, site_id, confidence, match_type)
└── Next: Queue matched products for canonical sync

Daily Canonical Sync (Standard LLM)
├── Input: Products matched yesterday
├── Process: Extract/generate canonical record
└── Output: Oscar Product records
```

### Canonical Record Structure (from canonical-product-model.md)

```python
canonical_record = {
    # Identity
    "product_id": "...",                   # Oscar PK
    "upc": "...",                          # Canonical SKU
    "supplier_sku": "...",                 # Original
    
    # Naming
    "title": "Arcteryx Beta AR Jacket Men's Black L",
    "short_name": "Куртка Beta AR",        # Marketing name
    "product_type": "Налобний ліхтар",     # Functional type
    
    # Classification
    "product_class": "Apparel",            # Oscar Class
    "category": "outdoor.jackets.winter",  # Primary category
    
    # Attributes
    "brand": 123,                          # FK to brand
    "model": "beta-ar",
    "color": "black",                      # Normalized
    "size": "L",                           # Normalized
    "gender": "male",
    "tech_specs": {                        # JSON
        "material": "Gore-Tex Pro",
        "weight_g": 450,
    },
}
```

**Extraction Strategy:**
1. Match identifies: supplier_id → site_id
2. Canonical worker reads enrichment data from DealerProduct
3. Merges: site catalog data + supplier attributes + NER results
4. Creates/updates Oscar Product

---

## Integration with ContextRouter

### New Provider: `rlm/*`

Already added to `contextrouter/modules/models/llm/rlm.py`:

```python
from contextrouter.modules.models import model_registry

# Create RLM-wrapped model
model = model_registry.create_llm(
    "rlm/gpt-5-mini",  # Uses GPT-5-mini as base, with recursive capabilities
    config=config,
    environment="docker",  # Isolated execution
)

# Or via fallback chain
model = model_registry.get_llm_with_fallback(
    key="rlm/gpt-5-mini",
    fallback_keys=["openai/gpt-5-mini"],  # Fallback to standard if RLM fails
    config=config,
)
```

### Environment Options

| Environment | Use Case | Latency | Safety |
|-------------|----------|---------|--------|
| `local` | Development, trusted inputs | Fastest | Low |
| `docker` | Production, untrusted data | Medium | High |
| `modal` | Cloud, auto-scaling | Variable | High |
| `prime` | High-performance cloud | Variable | High |

---

## Matcher Agent Enhancement

### New: RLM-Powered Bulk Match

```
contextrouter/cortex/graphs/commerce/matcher/
├── graph.py
├── nodes.py
├── state.py
└── rlm_bulk_matcher.py  ← NEW: RLM integration
```

### `rlm_bulk_matcher.py`

```python
from contextrouter.modules.models.llm import RLMLLM, RLMContextHandler

async def rlm_bulk_match_node(state: MatcherState) -> dict:
    """
    Use RLM to match ALL supplier products to site products in one pass.
    
    RLM handles:
    1. Indexing site products by multiple keys (SKU, brand, name tokens)
    2. Iterating through supplier products programmatically
    3. Multi-factor comparison for each candidate pair
    4. Sub-LLM calls for semantic disambiguation
    5. Returning comprehensive match results
    """
    supplier_products = state["supplier_products"]
    site_products = state["site_products"]
    taxonomy = state.get("taxonomy", {})
    
    config = get_core_config()
    
    # Create RLM model
    rlm = model_registry.create_llm(
        "rlm/gpt-5-mini",
        config=config,
        environment="docker",
        log_dir="./logs/matcher",  # Enable trajectory visualization
    )
    
    # Prepare RLM prompt
    prompt = RLMContextHandler.prepare_product_matching_prompt(
        supplier_products=supplier_products,
        site_products=site_products,
        matching_instructions=DEEP_MATCHING_INSTRUCTIONS,
    )
    
    # Execute RLM matching
    response = await rlm.generate(ModelRequest(
        system="You are a product matching expert. Match supplier products to site catalog.",
        parts=[TextPart(text=prompt)],
        temperature=0.3,
        max_output_tokens=50000,  # Large output for comprehensive results
    ))
    
    # Parse match results
    matches = json.loads(response.text)
    
    return {
        "matches": matches,
        "match_count": len(matches),
        "unmatched": [
            p for p in supplier_products 
            if p["id"] not in {m["supplier_id"] for m in matches}
        ],
    }
```

### Deep Matching Instructions

```python
DEEP_MATCHING_INSTRUCTIONS = """
TASK: Deep Product Matching

You have access to two datasets as Python variables:
- `supplier_products`: List[dict] — 50,000 supplier products
- `site_products`: List[dict] — 10,000 site catalog products

PHASE 1: INDEX SITE PRODUCTS
Build multiple indexes for fast lookup:
```python
sku_index = {}      # SKU → site_product
brand_index = {}    # brand → list[site_product]
name_index = {}     # normalized_name → site_product
category_index = {} # category_path → list[site_product]

for product in site_products:
    # ... indexing logic
```

PHASE 2: DECOMPOSE TO FACTORS
For each product (supplier and site), extract comparison factors:
- brand (normalized: lowercase, no special chars)
- model (extracted from name)
- product_type (jacket, boots, backpack, etc.)
- gender (male, female, unisex, kids)
- size (normalized: XL, 42, etc.)
- color (normalized to canonical)
- material/technology (gore-tex, vibram, etc.)
- sku_normalized (stripped of supplier prefixes)
- name_tokens (cleaned word list)

PHASE 3: CANDIDATE SELECTION
For each supplier_product:
1. Try exact SKU match → confidence 1.0
2. Try brand + model match → confidence 0.9
3. Try brand + product_type + size → confidence 0.8
4. If no candidates, use name token overlap scoring

PHASE 4: SEMANTIC DISAMBIGUATION
For ambiguous cases (multiple candidates with similar scores):
- Call sub-LLM to compare product descriptions
- Use sub-LLM to verify technology/material match
- Apply tie-breaking rules

PHASE 5: OUTPUT
Return JSON list:
[
  {
    "supplier_id": "SUP-12345",
    "supplier_name": "Куртка Arcteryx Beta AR XL",
    "site_id": "SITE-67890",
    "site_name": "Arcteryx Beta AR Jacket Men",
    "confidence": 0.95,
    "match_type": "brand_model",
    "factors_matched": ["brand", "model", "gender"],
    "factors_mismatched": ["size"],  # Size variant difference
    "notes": "Supplier has XL, site is size-agnostic parent"
  }
]

If no match found, include in unmatched list with reason.
"""
```

---

## Workflow Integration

### Temporal Workflow: `bulk_match_products`

```python
@workflow.defn
class BulkMatchProductsWorkflow:
    """
    Weekly workflow to match ALL unlinked supplier products.
    
    Uses RLM for deep analysis of 50k supplier → 10k site matching.
    """
    
    @workflow.run
    async def run(self, input: BulkMatchInput) -> BulkMatchResult:
        # 1. Fetch all unlinked supplier products
        supplier_products = await workflow.execute_activity(
            fetch_unlinked_products,
            args=[input.tenant_id],
            start_to_close_timeout=timedelta(minutes=10),
        )
        
        # 2. Fetch site catalog
        site_products = await workflow.execute_activity(
            fetch_site_catalog,
            args=[input.tenant_id],
            start_to_close_timeout=timedelta(minutes=5),
        )
        
        # 3. RLM Deep Matching (may take 30-60 minutes for full dataset)
        matches = await workflow.execute_activity(
            rlm_bulk_match,
            args=[supplier_products, site_products],
            start_to_close_timeout=timedelta(hours=2),
            heartbeat_timeout=timedelta(minutes=5),
        )
        
        # 4. Apply matches with confidence threshold
        applied = await workflow.execute_activity(
            apply_matches,
            args=[matches, input.confidence_threshold],
            start_to_close_timeout=timedelta(minutes=10),
        )
        
        return BulkMatchResult(
            total_supplier=len(supplier_products),
            total_matched=len(matches["matches"]),
            auto_linked=applied["auto_linked"],
            pending_review=applied["pending_review"],
        )
```

---

## Performance Expectations

### Cost Analysis

| Approach | Products | LLM Calls | Est. Tokens | Cost |
|----------|----------|-----------|-------------|------|
| Current (batch of 50) | 50,000 | 1,000 | ~20M | $60+ |
| RLM (single deep pass) | 50,000 | 1-10 | ~5M | $15-20 |

**Savings: 60-70% cost reduction**

### Quality Improvement

| Metric | Current | Expected with RLM |
|--------|---------|-------------------|
| Auto-match rate | 60% | 85%+ |
| False positive rate | 5% | <2% |
| Unmatched (needs human) | 40% | 15% |

---

## Implementation Phases

### Phase 1: RLM Provider (COMPLETED ✅)
- [x] Create `contextrouter/modules/models/llm/rlm.py`
- [x] Add `rlm/*` to `BUILTIN_LLMS` registry
- [x] Create `RLMContextHandler` helper class
- [x] Export in `__init__.py`
- [x] Add `tool.hatch.metadata.allow-direct-references = true` for Git deps
- [x] Document in `modules/models/README.md`

### Phase 2: Matcher Integration (COMPLETED ✅)
- [x] Create `matcher/rlm_bulk.py` with `RLMBulkMatcher` class
- [x] Create `rlm_bulk_match_node` LangGraph node
- [x] Update `MatcherState` → `RLMBulkMatcherState` for bulk mode
- [x] Create `create_rlm_bulk_matcher_subgraph()` factory
- [x] Add fallback to SKU-only matching when RLM not installed
- [ ] Test with sample dataset (1k × 1k)

### Phase 3: NER & Taxonomy Enhancement (COMPLETED ✅)
- [x] Enhance NER prompt with `short_name`, `size_from_name`, `color_from_name`, `gender_from_name`
- [x] Add SKU parsing helper to extract size/color from article codes (`matcher/sku_parser.py`)
- [x] Add combo size patterns (L-XL, L/XL, 44-46) for Abris supplier
- [x] Create taxonomy/KG data loaders for RLM variables (`matcher/data_loaders.py`)
- [x] Load taxonomy domains (category, color, size, gender) as RLM variables
- [x] Load KG edges for technology/brand-based matching

### Phase 4: Temporal Workflow (TODO)
- [ ] Create `BulkMatchProductsWorkflow`
- [ ] Create `CanonicalSyncWorkflow` (separate from matching)
- [ ] Add scheduling (weekly for match, daily for canonical)
- [ ] Implement confidence thresholds
- [ ] Add human review queue integration

### Phase 5: E2E Testing (TODO)
- [ ] Test full 50k × 10k matching
- [ ] Measure latency and cost
- [ ] Validate match quality
- [ ] Tune matching instructions

---

## Additional Use Cases

### 1. Gardener Taxonomy Classification
RLM for classifying products against 1000+ category taxonomy:

```python
# Product → 1200 categories
# RLM navigates taxonomy tree programmatically
result = rlm.completion("""
`taxonomy` contains 1200 categories as a tree.
`product` contains the item to classify.

Navigate the tree using code:
1. Start at root categories
2. Filter to relevant branches (outdoor, apparel, etc.)
3. Drill down to leaf categories
4. Use sub-LLM for final selection
""")
```

### 2. Supplier Data Normalization
Bulk normalization of 50k product names/descriptions:

```python
result = rlm.completion("""
`products` contains 50k items with raw names.
`brand_variations` contains known brand aliases.

Write code to:
1. Extract brand from each name
2. Normalize using variations dictionary
3. Extract model, size, color
4. Return normalized product list
""")
```

### 3. Knowledge Graph Extraction
Extract technologies, materials, relations from product descriptions:

```python
result = rlm.completion("""
`products` contains 10k products with descriptions.
`known_technologies` contains 500 known tech names.

For each product:
1. Find technology mentions in description
2. Extract USES relations
3. Identify material mentions
4. Build knowledge graph edges
""")
```

---

## Dependencies

### Python Packages

```toml
# pyproject.toml
[project.optional-dependencies]
rlm = [
    "rlm>=0.1.0",  # Core RLM library
]
```

### Environment Variables

```bash
# .env
OPENAI_API_KEY=sk-xxx  # Required for RLM OpenAI backend

# Optional: for isolated environments
MODAL_TOKEN_ID=xxx     # For Modal sandboxes
MODAL_TOKEN_SECRET=xxx
PRIME_API_KEY=xxx      # For Prime Intellect sandboxes
```

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| RLM library not production-ready | Fallback to standard batch matching |
| Long execution time (hours) | Temporal heartbeats, checkpointing |
| Code execution safety | Use Docker environment in production |
| Unpredictable cost | Set max_output_tokens limit, monitor usage |
| LLM generates incorrect code | Validation layer, retry with feedback |

---

## Success Criteria

1. **Match rate ≥85%** of supplier products to site catalog
2. **Cost reduction ≥50%** compared to current approach
3. **Execution time <2 hours** for full 50k dataset
4. **False positive rate <2%** on auto-linked matches
5. **Human review queue reduced by 60%**
