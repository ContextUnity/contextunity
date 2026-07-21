# Supplier Integration Workflow Guide

This guide describes how to integrate a new supplier/dealer into the ContextUnity harvester and normalization pipeline.

## Overview

Integrating a new supplier involves:
1. Configuring the supplier metadata and sources.
2. Implementing the parsing logic (Loader).
3. Implementing the data normalization (Transformer).
4. Running classification and attribute extraction ([Gardener Workflow Guide](file:///.agents/workflows/commerce-gardener.md)).
5. Downloading and optimizing product images ([Image Pipeline Workflow Guide](file:///.agents/workflows/commerce-image-pipeline.md)).

---

## Step-by-Step Integration

### Step 1: Add Configuration
Create a configuration file: `config/suppliers/<supplier_code>.toml`.

```toml
[supplier]
name = "Supplier Name"
dealer_code = "SUPPLIER_CODE"

[[supplier.sources]]
id = "primary_price"
type = "http"
url = "https://example.com/feed.xml"
format = "xml"
currency = "UAH"
brands = ["BRAND_A", "BRAND_B"]
```

### Step 2: Implement Loader & Transformer
Create the supplier integration module: `src/harvester/transform/suppliers/<supplier_code>.py`.

```python
from pathlib import Path
from typing import Any
from harvester.registry import SupplierRegistry

def load_raw_supplier(path: Path) -> dict[str, Any]:
    """Parse supplier feed file and return raw JSON-serializable payload."""
    # Read file and build a dict
    rows = []
    # parse logic...
    return {"rows": rows}

def transform_supplier(payload: dict[str, Any], **kwargs) -> dict[str, Any]:
    """Normalize raw payload into standard items."""
    items = []
    for row in payload.get("rows", []):
        item = {
            "name": row.get("title"),
            "brand": row.get("vendor"),
            "original_sku": row.get("article"),
            "stock_qty": float(row.get("stock", 0)),
            "prices": {
                "dealer_price": float(row.get("price_usd", 0)),
            },
            "currency": "USD",
        }
        items.append(item)
    return {"items": items}

# Register the loader and transformer
SupplierRegistry.register_loader("SUPPLIER_CODE", "primary_price", load_raw_supplier, "xml")
SupplierRegistry.register_transformer("SUPPLIER_CODE", "primary_price", transform_supplier)
```

### Step 3: Implement Fetcher (Optional)
If the supplier requires a custom retrieval method (e.g., custom HTTP authorization, SFTP, mail attachments):
1. Add a fetcher function in `src/harvester/ingest/fetchers/<fetcher_name>.py`.
2. Register it in `src/harvester/ingest/__init__.py` using `SupplierRegistry.register_fetcher("<fetcher_name>", fetcher_func)`.

### Step 4: Run Ingest & Transform Locally
Verify the ingestion and transformation processes run without errors:

```bash
# 1. Fetch raw data from source
uv run harvester fetch SUPPLIER_CODE primary_price

# 2. Run transformer and update PostgreSQL database
uv run harvester transform SUPPLIER_CODE
```

### Step 5: Normalize and Enrich Products
Once raw products are loaded into `DealerProduct`, run classification:
- Follow the [Gardener Workflow Guide](file:///.agents/workflows/commerce-gardener.md).
- Run:
  ```bash
  uv run manage.py gardener_normalize_supplier SUPPLIER_CODE
  ```

### Step 6: Process Images
- Follow the [Image Pipeline Workflow Guide](file:///.agents/workflows/commerce-image-pipeline.md).
- Run:
  ```bash
  uv run manage.py download_supplier_images SUPPLIER_CODE
  ```

---

## MemPalace Sync (Handoff)
Before ending your task, ensure MemPalace is aware of the new configuration and module:
```bash
python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py --apply
```
Pass the generated arguments to the active `mempalace_sync` MCP tool. The
incremental sync indexes the new configuration; do not start a daemon writer or
register a duplicate drawer manually.
