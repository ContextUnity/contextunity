# Commerce Product Normalization (Gardener) Workflow Guide

This guide describes how to run product categorization, taxonomy classification, field extraction, and pre-matcher enrichment for `DealerProduct` and `Oscar Product`.

## Overview

Gardener is the ContextUnity commerce enrichment engine. It takes raw dealer/supplier records and normalizes them into structured products.

## Processing Flow

```mermaid
graph TD
    Raw[Raw DealerProduct] --> Cat[Classify Category]
    Cat --> Path[Assign Taxonomy Path]
    Path --> Ext[Extract Attributes - Size/Color/EAN]
    Ext --> PM[Pre-Matcher Enrichment]
    PM --> Oscar[Oscar Product Candidate]
```

## CLI Operations

Run Gardener via CLI:

```bash
# Normalize a single dealer product by ID
uv run manage.py gardener_normalize_product <dealer_product_id>

# Normalize all pending dealer products for a supplier
uv run manage.py gardener_normalize_supplier <supplier_code> --limit 100

# Re-run normalization for previously failed items
uv run manage.py gardener_normalize_supplier <supplier_code> --failed-only
```

## Django / Python API

Use `GardenerService` in python code:

```python
from contextunity.commerce.gardener import GardenerService

service = GardenerService()

# Run the full pipeline
result = await service.normalize_dealer_product(
    dealer_product_id=456,
    force_update=False,
)

print(result.status)          # "success" or "failed"
print(result.category_path)    # e.g., "Footwear / Running Shoes"
print(result.attributes)       # e.g., {"size": "42", "color": "blue"}
```

## Key Tasks

### 1. Classification & Taxonomy Paths
Gardener uses LLM-based categorization mapped to the Oscar category tree:
- Inputs: `name`, `description`, `original_category_name`
- Output: Exact matching taxonomy node (e.g., `Apparel > Jackets > Rain Jackets`)
- Rules: Never generate a path not registered in `CategoryRegistry` or Oscar Category tree.

### 2. Field Extraction
Extract key-value pairs from `name` and `description`:
- Brands (normalized via `BrandRegistry` / `brands.toml`)
- EAN / UPC
- Color / Size
- Gender (Men, Women, Unisex)
- Technical Specs (e.g., Waterproof rating, fabric weight)

### 3. Pre-Matcher Enrichment
Generate a canonical search query and matching signature:
- Canonical Name: `{Brand} {Model} {Key Spec}` (e.g., `Patagonia Torrentshell 3L Jacket`)
- Signature: `{sku}-{size}-{color}` or similar identifier hash.

## Common Mistakes

| Mistake | Correction |
|---------|------------|
| Creating categories dynamically | Category tree must be predefined in Oscar before enrichment. |
| Overwriting manually enriched fields | Check `is_manually_edited` flag on the target model. If True, skip. |
| Ignoring brand aliases | Look up brand in `BrandRegistry.resolve_alias()` before saving. |
