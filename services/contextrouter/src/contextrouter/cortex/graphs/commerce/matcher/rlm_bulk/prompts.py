"""Prompts and instructions for RLM Bulk Matcher."""


# ============================================================================
# Matching Instructions
# ============================================================================

DEEP_MATCHING_INSTRUCTIONS = """
## TASK: Deep Product Matching

You have access to two datasets as Python variables:
- `supplier_products`: List[dict] — supplier products to match
- `site_products`: List[dict] — site catalog products (target)

Each product dict has fields like: id, sku, name, brand, category, params, description

## PHASE 1: INDEX SITE PRODUCTS

Build multiple indexes for O(1) lookup:
```python
from collections import defaultdict

sku_index = {}      # normalized_sku → site_product
brand_index = defaultdict(list)  # brand_lower → list[site_product]
name_tokens_index = defaultdict(list)  # word → list[site_product]

for p in site_products:
    sku_norm = normalize_sku(p.get('sku', ''))
    if sku_norm:
        sku_index[sku_norm] = p

    brand = (p.get('brand') or '').lower().strip()
    if brand:
        brand_index[brand].append(p)

    for token in tokenize_name(p.get('name', '')):
        name_tokens_index[token].append(p)
```

## PHASE 2: FACTOR DECOMPOSITION

For each product, extract normalized factors:
```python
def extract_factors(product):
    return {
        'brand': normalize_brand(product.get('brand', '')),
        'model': extract_model(product.get('name', '')),
        'product_type': extract_type(product.get('category', '')),
        'size': normalize_size(product.get('params', {}).get('size', '')),
        'color': normalize_color(product.get('params', {}).get('color', '')),
        'sku_normalized': normalize_sku(product.get('sku', '')),
        'name_tokens': set(tokenize_name(product.get('name', ''))),
    }
```

## PHASE 3: CANDIDATE SELECTION (for each supplier product)

1. **Exact SKU match** → confidence 1.0, match_type = "sku_exact"
2. **Brand + Model match** → confidence 0.9, match_type = "brand_model"
3. **Brand + ProductType + overlapping tokens** → confidence 0.7-0.85
4. **Token overlap scoring** → for remaining

```python
def find_candidates(supplier_factors, indexes):
    # Try SKU first
    if supplier_factors['sku_normalized'] in sku_index:
        return [(sku_index[supplier_factors['sku_normalized']], 1.0, 'sku_exact')]

    # Try brand + model
    candidates = []
    brand_matches = brand_index.get(supplier_factors['brand'], [])
    for site in brand_matches:
        site_factors = extract_factors(site)
        if supplier_factors['model'] == site_factors['model']:
            candidates.append((site, 0.9, 'brand_model'))

    if candidates:
        return candidates

    # Token overlap scoring
    ...
```

## PHASE 4: SEMANTIC DISAMBIGUATION

For ambiguous cases (multiple candidates with score >= 0.7):
```python
# Use sub-LLM for tie-breaking
answer = rlm.sub_completion(f'''
Compare these two products:
Supplier: {supplier['name']} - {supplier.get('description', '')[:200]}
Site: {candidate['name']} - {candidate.get('description', '')[:200]}

Are these the SAME product (just from different suppliers)?
Answer: YES or NO with confidence (0.0-1.0)
''')
```

## PHASE 5: OUTPUT FORMAT

Return FINAL_VAR(matches) where matches is a JSON list:
```json
[
  {
    "supplier_id": "SUP-12345",
    "supplier_name": "Куртка Arcteryx Beta AR XL",
    "site_id": "SITE-67890",
    "site_name": "Arcteryx Beta AR Jacket",
    "confidence": 0.95,
    "match_type": "brand_model",
    "factors_matched": ["brand", "model", "product_type"],
    "factors_mismatched": ["size"],
    "notes": "Supplier has size XL, site is parent product"
  },
  {
    "supplier_id": "SUP-99999",
    "supplier_name": "Unknown Product",
    "site_id": null,
    "site_name": null,
    "confidence": 0.0,
    "match_type": "unmatched",
    "factors_matched": [],
    "factors_mismatched": [],
    "notes": "No matching brand in catalog"
  }
]
```

## HELPER FUNCTIONS TO IMPLEMENT

```python
def normalize_sku(sku: str) -> str:
    \"\"\"Remove common prefixes, lowercase, strip non-alphanumeric.\"\"\"
    import re
    return re.sub(r'[^a-z0-9]', '', sku.lower())

def normalize_brand(brand: str) -> str:
    \"\"\"Lowercase, handle variations (arc'teryx → arcteryx).\"\"\"
    return brand.lower().replace("'", "").replace("-", "").strip()

def tokenize_name(name: str) -> list[str]:
    \"\"\"Split name into searchable tokens.\"\"\"
    import re
    return [w.lower() for w in re.split(r'[\\s\\-_/]+', name) if len(w) > 2]

def extract_model(name: str) -> str:
    \"\"\"Extract model name from product name.\"\"\"
    # Implement based on your naming conventions
    pass

def normalize_size(size: str) -> str:
    \"\"\"Normalize size: 'XL', 'extra large' → 'xl'.\"\"\"
    return size.lower().strip()

def normalize_color(color: str) -> str:
    \"\"\"Normalize color names.\"\"\"
    return color.lower().strip()
```

## EXECUTION

Iterate through ALL supplier products and build the complete matches list.
Handle exceptions gracefully - if one product fails, log and continue.
"""


# ============================================================================
# RLM Bulk Matcher
# ============================================================================
