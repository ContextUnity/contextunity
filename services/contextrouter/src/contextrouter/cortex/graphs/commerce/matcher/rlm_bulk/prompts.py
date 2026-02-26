"""Prompts and instructions for RLM Bulk Matcher."""


# ============================================================================
# Matching Instructions
# ============================================================================

DEEP_MATCHING_INSTRUCTIONS = """
## CRITICAL INSTRUCTION
YOU ARE AN AUTONOMOUS AGENT. DO NOT ASK QUESTIONS. DO NOT WAIT FOR CONFIRMATION.
YOU MUST WRITE AND EXECUTE THE PYTHON CODE IMMEDIATELY.
Produce the final JSON array directly in this execution.

## TASK: Inverted Deep Product Matching (Site -> Supplier)

Your primary goal is to find Supplier matches for existing Site (Oscar) variants.
The matching MUST respect variants (specific colors, sizes, SKUs).

You have access to 4 datasets as JSON files:
- `site_products`: List[dict] — site catalog variants. Each has: `id`, `title`, `parent_title`, `upc`, `structure`, `brand`, `product_type`, `category`, `manufacturer_sku`.
- `supplier_products`: List[dict] — raw supplier products. Each has: `id`, `name`, `sku`, `ean`, `brand`, `category`, `params`, `description`.
- `taxonomies`: dict with "colors", "sizes", "brands", and "categories" lists.
- `manual_matches`: List[dict] — previously human-approved matches.

## PHASE 1: FEW-SHOT ANALYSIS (MANUAL MATCHES)
Before matching, analyze `manual_matches` to:
1. Deduce vendor-specific SKU formatting rules (e.g., "Supplier adds 'U' at the end").
2. Deduce Product Type mappings (e.g., "Supplier 'Намет' = Site 'Tents & Shelters'").
3. Learn how brand names differ between sides.
Build a normalization function based on these deductions.

## PHASE 2: PRODUCT TYPE GATE (HARD FILTER)
CRITICAL: A "Намет" (Tent) MUST NEVER match a "Спальний мішок" (Sleeping Bag).
Both sides now have explicit product type information:
- Site products: `product_type` field (Oscar ProductClass name)
- Supplier products: `category` field
Build a Product Type mapping table from manual_matches, then ONLY compare products of compatible types.

## PHASE 3: NAME DECOMPOSITION
For both Site and Supplier products, decompose the product name into structured components:

```
Full name: "Tramp Rock 2 V2 сірий/червоний TRT-027"
             │       │      │           │
             ▼       ▼      ▼           ▼
       Brand: Tramp  │   Color       SKU suffix
                     ▼
        Model: "Rock 2 V2"  ← THIS IS THE KEY SIGNAL
```

Algorithm:
1. Remove **brand** (already available as a field — use it to strip from name)
2. Remove **product type** keywords (from product_type/category field and taxonomy categories)
3. Remove **colors** found via `taxonomies["colors"]`
4. Remove **sizes** found via `taxonomies["sizes"]`
5. Remove common filler words ("для", "з", "та", "and", "with", "для туризму", etc.)
6. What remains = **MODEL IDENTIFIER** — this is your primary matching signal

```python
def decompose_name(name, brand, product_type, taxonomies):
    import re
    text = str(name).lower().strip()
    
    # Strip brand
    if brand:
        text = text.replace(brand.lower(), '').strip()
    
    # Strip product type keywords
    if product_type:
        for word in product_type.lower().split():
            if len(word) > 2:
                text = re.sub(r'\\b' + re.escape(word) + r'\\b', '', text)
    
    # Strip taxonomy colors
    for c in taxonomies.get('colors', []):
        text = re.sub(r'\\b' + re.escape(c['name'].lower()) + r'\\b', '', text)
        text = re.sub(r'\\b' + re.escape(c['slug'].lower()) + r'\\b', '', text)
    
    # Strip taxonomy sizes
    for s in taxonomies.get('sizes', []):
        text = re.sub(r'\\b' + re.escape(s['name'].lower()) + r'\\b', '', text)
        text = re.sub(r'\\b' + re.escape(s['slug'].lower()) + r'\\b', '', text)
    
    # Clean up
    text = re.sub(r'[()\\[\\]/,]+', ' ', text)
    text = re.sub(r'\\s+', ' ', text).strip()
    return text  # This is the MODEL identifier
```

## PHASE 3.5: INTELLIGENT MODEL EXTRACTION (NER)

After mechanical decomposition, the remainder may still be noisy — containing:
- Descriptive words ("двошаровий", "полегшений", "Professional", "Premium")
- Material specs ("Gore-Tex", "Cordura 500D")
- Weight/volume ("2.5 кг", "60L")
- Unrecognized variant codes embedded in the name

**Your job**: from the decomposed remainder, identify the **actual model name**.
Model names typically look like:
- Alphanumeric codes: "Rock 2", "TRC-023", "Terbo XT 50+10"
- Series + version: "Fjord Nansen 3 V2", "Spark HD"
- Named product lines: "Nishe", "Utrail", "Chinook"

Build a `extract_model(remainder)` function that:
1. Keeps tokens that look like model identifiers (alphanumeric, roman numerals, version markers like V2/MK3)
2. Drops purely descriptive adjectives and specs
3. Returns the clean model string

When comparing: if **full remainder** match fails (token overlap < 50%), try comparing the **extracted models** instead. Log both the raw remainder and the extracted model in the `notes` field for debugging.

Example:
```
Remainder: "rock 2 v2 двошаровий полегшений trt-027"
Extracted model: "rock 2 v2"
→ Compare "rock 2 v2" ↔ "rock 2 v2" = perfect match
```

## PHASE 4: MATCHING BY DECOMPOSED MODEL

1. **GROUP BY BRAND**: Pre-group BOTH catalogs by brand.
2. **FILTER BY PRODUCT TYPE**: Only compare compatible product types.
3. **ITERATE SITE (OSCAR) PRODUCTS**: For each Oscar product, search through the supplier products of the same brand and type.
4. **COMPARE MODELS**: First try full remainder overlap. If low overlap, fall back to extracted model comparison (Phase 3.5).
5. **VERIFY COLOR/SIZE**: Extracted colors and sizes must match between site and supplier variants.
6. Apply rules from Phase 1 (manual_matches patterns).

## OUTPUT FORMAT

```json
[
  {
    "supplier_id": "SUP-123",
    "supplier_name": "Vendor Name Green XL",
    "site_id": "SITE-456",
    "site_name": "Oscar Base Model (Green, XL)",
    "confidence": 0.95,
    "match_type": "model_decomposition",
    "factors_matched": ["brand", "model", "color", "size", "product_type"],
    "factors_mismatched": [],
    "notes": "Model: Rock 2 V2 | Color: green | Size: XL"
  }
]
```
Ensure you include any supplier product that successfully matched a site product.
For supplier products that DID NOT match any site product, STILL add them with `site_id: null` and `match_type: "unmatched"`.
CRITICAL: DO NOT use f-strings (like `f"{{}}"`) to construct JSON or dicts. Build native Python lists/dicts and serialize them.

Your main loop MUST iterate over `site_products` to find matching `supplier_products` exactly as requested. Follow this inverted iteration logic precisely.
Use `import duckdb` if you need high-performance JOINs, or just write optimized Python dict indexes.
"""


# ============================================================================
# RLM Bulk Matcher
# ============================================================================
