---
name: Gardener Operations
description: Product normalization via Gardener — taxonomy classification, field extraction, and pre-matcher enrichment for DealerProduct and Oscar Product.
---

# Gardener Operations Skill

Use this skill when working on the Gardener subsystem — the product normalizer that processes raw product data into structured, searchable fields.

## What Gardener Does

Gardener is a **product normalizer** that:
1. Takes raw product names (e.g., "Куртка мембранна чол Marmot PreCip Eco 41200 Nori L")
2. Extracts structured fields: `product_type`, `model_name`, `manufacturer_sku`, `normalized_color`, `normalized_size`, `gender`
3. Maps to site taxonomy: `normalized_category` from `categories.yaml`
4. Runs BEFORE Matcher to enable normalized-vs-normalized comparison

## Architecture

```
Gardener runs as a separate step, per-brand, per-source:

  Gardener(brand=X, source=dealer)  →  normalize DealerProducts
  Gardener(brand=X, source=oscar)   →  normalize Oscar Products
  Matcher(brand=X)                  →  compare normalized data
```

### Key Rule: Source Isolation

> **NEVER mix DealerProduct and Oscar Product in one LLM call.**
> Few-shot examples must come ONLY from the same source (dealer→dealer, oscar→oscar).
> Cross-source contamination causes hallucinations.

## File Locations

### Router (Gardener Graph)
```
services/contextrouter/src/contextrouter/cortex/graphs/commerce/gardener/
├── graph.py       # LangGraph definition (3 nodes)
├── state.py       # GardenerState TypedDict
├── nodes.py       # fetch_and_prepare, normalize, write_results
└── prompts/       # Normalization prompt templates
    └── normalize.txt
```

### Commerce (Models + BiDi + UI)
```
services/contextcommerce/src/
├── harvester/
│   ├── models/products.py     # DealerProduct (normalized fields)
│   ├── normalizer.py          # Deterministic normalizer (YAML synonym lookup)
│   └── management/commands/
│       └── normalize.py       # Management command
├── catalogue/models.py        # Product.normalized_data JSON field
├── mcp/tools/suppliers/       # BiDi endpoints for Gardener
└── pim/views/normalization.py # PIM normalization table
```

### Taxonomy Files (Project-level)
```
<project>/pim/harvester/metadata/
├── categories.yaml   # 258 categories with keywords
├── colors.yaml       # 47 colors with 500+ synonyms + regex patterns
└── sizes.yaml        # 10 size groups (clothing, footwear, sleeping bags, etc.)
```

## Two-Pass Normalization

### Pass 1: Deterministic (no LLM)
Synonym lookup from YAML taxonomy files. Covers ~60-70% of colors and sizes.

```python
from src.harvester.normalizer import deterministic_normalize

resolved, unresolved = deterministic_normalize(products, taxonomy)
# resolved: products where color/size matched YAML synonyms
# unresolved: products needing LLM extraction
```

### Pass 2: LLM (gpt-5-mini, single call)
For unresolved products + field extraction (product_type, model_name, manufacturer_sku).

Uses `CONTEXTROUTER_GARDENER_MODEL` (default: `openai/gpt-5-mini`).

## Running Gardener

### Management Command
```bash
cd services/contextcommerce

# Normalize dealer products for a brand
uv run python manage.py normalize --brand "Marmot" --source dealer --batch 50

# Normalize oscar products for a brand
uv run python manage.py normalize --brand "Marmot" --source oscar --batch 50

# Normalize all dealer products
uv run python manage.py normalize --all --source dealer --batch 50

# Normalize specific dealer's products
uv run python manage.py normalize --dealer gorgany --batch 50
```

### Via Router (as part of Matcher flow)
```python
# 1. Gardener normalizes new dealer products
await client.execute_agent("gardener", {
    "brand": "Marmot", "source": "dealer", "only_new": True
})

# 2. Gardener normalizes new oscar products
await client.execute_agent("gardener", {
    "brand": "Marmot", "source": "oscar", "only_new": True
})

# 3. Matcher runs on normalized data
await client.execute_agent("rlm_bulk_matcher", {
    "target_brand": "Marmot"
})
```

### Via PIM UI
Navigate to `/pim/normalization/` → select products → "🔄 Перенормалізувати" with optional prompt hint.

## Data Model

### DealerProduct Normalized Fields
```python
normalized_category   # "clothing/jackets_hard" (from categories.yaml)
normalized_color      # "green" (from colors.yaml)
normalized_size       # "L" (from sizes.yaml)
product_type          # "Куртка" (LLM extracted)
model_name            # "PreCip Eco" (LLM extracted)
variant               # "Nori, L" (original, DO NOT MODIFY)

enrichment = {
    "gardener": {
        "version": "2.0",
        "normalized_at": "2026-03-05T06:00:00",
        "original_color": "Nori",
        "manufacturer_sku": "41200",
        "gender": "men",
        "method": "llm",       # or "deterministic", "manual", "llm_with_hint"
        "confidence": 0.92,
        "custom_hint": null,   # operator hint if method == "llm_with_hint"
        "taxonomy_candidates": []
    }
}
```

### Oscar Product Normalized Data
```python
catalogue.Product.normalized_data = {
    "product_type": "Куртка",
    "model_name": "PreCip Eco",
    "manufacturer_sku": "41200",
    "normalized_category": "clothing/jackets_hard",
    "normalized_color": "green",
    "original_color": "Nori",
    "normalized_size": "L",
    "gender": "men",
    "gardener_version": "2.0",
    "normalized_at": "2026-03-05T06:00:00"
}
```

## Few-Shot Examples

When normalizing products, load already-normalized products of the **same brand AND same source** as few-shot examples (max 10). This ensures brand-consistent normalization.

```python
# For dealer products:
examples = DealerProduct.objects.filter(
    brand__name__iexact=brand,
    enrichment__gardener__version="2.0",
).values(...)[:10]

# For oscar products:
examples = Product.objects.filter(
    brand__name__iexact=brand,
    normalized_data__gardener_version="2.0",
).values(...)[:10]
```

## Matcher Integration

After Gardener runs, Matcher uses 3 stages:

| Stage | Method | Cost |
|-------|--------|------|
| **1. Exact** | EAN, manufacturer_sku match | Free |
| **2. Normalized** | brand + model_name + product_type + color + size | Free |
| **3. RLM** | Mercury-2 recursive matching (only unmatched) | Paid |

Expected: Stages 1+2 cover ~60-70% of matches, reducing RLM costs.

## Common Issues

### Gardener import error
Current `from ....llm import get_llm` is broken. Fix: use `model_registry.get_llm_with_fallback()`.

### Supplier data inconsistency
Different suppliers provide different fields. Always check `params` JSON:
- Gorgany: `params.color`, `params.size` (separate)
- Shambala: everything in `name` (extract via LLM)
- CampingTrade: `params.article` (article code)

### Taxonomy candidates
When Gardener encounters unknown values, store candidates:
```python
enrichment["gardener"]["taxonomy_candidates"] = [{
    "field": "color",
    "raw_value": "Dusty Teal",
    "suggested_parent": "teal",
    "confidence": 0.85
}]
```
Review candidates in PIM UI → approve → add synonym to YAML.
