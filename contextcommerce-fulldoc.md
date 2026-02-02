# ContextCommerce — Full Documentation

**The Domain Layer of ContextUnity**

ContextCommerce is the e-commerce and Product Information Management (PIM) platform. Built on Django, it manages product catalogs, supplier integrations, and provides the business domain for AI agents.

---

## Overview

ContextCommerce serves as the business domain layer. It handles:
- **Product Catalog** — Master product database with rich attributes
- **Supplier Harvesting** — Import feeds from multiple vendors
- **Taxonomy Definitions** — Categories, colors, sizes, brands (synced to Brain)
- **Channel Sync** — Push products to external platforms (Horoshop, Prom)

### Architecture Pattern

Commerce contains the **data models** and **business rules**, while **Worker** handles execution and **Router** handles intelligence.

---

## Architecture

```
┌────────────────────────────────────────────────────────────────────────────┐
│                            ContextCommerce                                  │
├────────────────────────────────────────────────────────────────────────────┤
│                                                                            │
│  src/                                                                      │
│  ├── catalogue/              ← Product models (Django Oscar)               │
│  │   ├── models.py                                                         │
│  │   └── migrations/                                                       │
│  │                                                                         │
│  ├── harvester/              ← Supplier ingestion                          │
│  │   ├── models.py           ← DealerProduct, ImportRaw                    │
│  │   ├── transformers/       ← Supplier-specific parsers                   │
│  │   │   ├── base.py                                                       │
│  │   │   ├── excel.py                                                      │
│  │   │   └── suppliers/                                                    │
│  │   │       ├── camping_trade.py                                          │
│  │   │       └── supplier_x.py                                             │
│  │   ├── metadata/           ← Taxonomy YAML definitions                   │
│  │   │   ├── categories.yaml                                               │
│  │   │   ├── colors.yaml                                                   │
│  │   │   └── sizes.yaml                                                    │
│  │   └── management/commands/                                              │
│  │       ├── taxonomy_sync.py                                              │
│  │       └── harvester_run.py                                              │
│  │                                                                         │
│  ├── modules/                ← Temporal workflow definitions               │
│  │   ├── gardener/           ← Enrichment activities                       │
│  │   ├── matcher/            ← Product matching activities                 │
│  │   └── sync/               ← Channel sync activities                     │
│  │                                                                         │
│  ├── editor_ui/              ← AG-UI product editor                        │
│  │                                                                         │
│  └── config/                 ← Django settings                             │
│      └── settings.py                                                       │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## Data Models

### Core Entities

#### Product (Oscar)
Master product record with rich attributes.

```python
from oscar.apps.catalogue.models import Product

product = Product.objects.create(
    title="Winter Jacket",
    upc="12345",
    structure="standalone",
    product_class=jacket_class,
)
```

#### DealerProduct
Supplier-specific product records.

```python
class DealerProduct(models.Model):
    dealer = models.ForeignKey(Dealer)
    external_id = models.CharField(max_length=100)
    raw_data = models.JSONField()
    
    # Matching
    matched_product = models.ForeignKey(Product, null=True)
    match_confidence = models.FloatField(default=0)
    match_status = models.CharField(choices=MATCH_STATUSES)
    
    # Pricing
    price = models.DecimalField()
    rrp = models.DecimalField(null=True)
    stock = models.IntegerField(default=0)
    
    # Enrichment status
    enrichment_status = models.CharField(choices=ENRICHMENT_STATUSES)
    category_path = models.CharField(max_length=500, null=True)
```

#### ImportRaw
Raw import history for audit.

```python
class ImportRaw(models.Model):
    dealer = models.ForeignKey(Dealer)
    imported_at = models.DateTimeField(auto_now_add=True)
    file_hash = models.CharField(max_length=64)
    row_count = models.IntegerField()
    status = models.CharField(choices=IMPORT_STATUSES)
    error_log = models.TextField(null=True)
```

---

## Harvester System

### Transformer Pattern

Each supplier has a dedicated transformer:

```python
# src/harvester/transformers/suppliers/camping_trade.py
from harvester.transformers.base import BaseTransformer

class CampingTradeTransformer(BaseTransformer):
    SUPPLIER_CODE = "camping-trade"
    
    def parse_row(self, row: dict) -> DealerProductData:
        return DealerProductData(
            external_id=row["SKU"],
            title=row["Название"],
            price=Decimal(row["Цена"]),
            rrp=Decimal(row.get("РРЦ", 0)),
            stock=int(row.get("Остаток", 0)),
            raw_data=row,
        )
    
    def validate(self, data: DealerProductData) -> list[str]:
        errors = []
        if not data.external_id:
            errors.append("Missing SKU")
        return errors
```

### Registration

```python
# src/harvester/transformers/__init__.py
from harvester.transformers.suppliers.camping_trade import CampingTradeTransformer

TRANSFORMERS = {
    "camping-trade": CampingTradeTransformer,
    "supplier-x": SupplierXTransformer,
}
```

### Running Harvester

```bash
# Via CLI
mise run harvest --supplier camping-trade

# Via Django command
uv run python manage.py harvester_run --supplier camping-trade

# Full refresh
uv run python manage.py harvester_run --supplier camping-trade --full
```

---

## Taxonomy Management

### YAML Definitions

```yaml
# src/harvester/metadata/categories.yaml
categories:
  - code: clothing
    name_uk: Одяг
    name_en: Clothing
    children:
      - code: jackets
        name_uk: Куртки
        name_en: Jackets
        children:
          - code: winter-jackets
            name_uk: Зимові куртки
            name_en: Winter Jackets
```

### Sync to Brain

```bash
# Push taxonomy to Brain
mise run taxonomy_sync

# Or via Python
from harvester.management.commands.taxonomy_sync import sync_taxonomy
await sync_taxonomy(domain="category")
```

---

## Workflow Integration

Commerce defines Temporal activities that Worker executes.

### Gardener Activities

```python
# src/modules/gardener/activities.py
from temporalio import activity

@activity.defn
async def classify_products(product_ids: list[str]) -> dict:
    """Called by Worker, uses Router for AI classification."""
    from contextrouter.cortex import run_gardener
    
    products = DealerProduct.objects.filter(id__in=product_ids)
    results = await run_gardener(products)
    
    for product_id, category in results.items():
        DealerProduct.objects.filter(id=product_id).update(
            category_path=category,
            enrichment_status="classified"
        )
    
    return {"processed": len(results)}
```

### Matcher Activities

```python
# src/modules/matcher/activities.py
@activity.defn
async def match_products(dealer_id: str, batch_size: int = 100) -> dict:
    """Match supplier products to catalog."""
    unmatched = DealerProduct.objects.filter(
        dealer_id=dealer_id,
        match_status="pending"
    )[:batch_size]
    
    catalog = Product.objects.all()
    matches = await run_matcher(unmatched, catalog)
    
    return {"matched": len(matches)}
```

### Brain Sync Workflows

Automatic synchronization of products to Brain knowledge store:

```python
# src/temporal/workflows/brain_sync.py
@workflow.defn
class SyncProductToBrainWorkflow:
    @workflow.run
    async def run(self, params: SyncProductParams) -> dict:
        # 1. Fetch product from Django
        product = await workflow.execute_activity("fetch_product", params.product_id)
        
        # 2. Generate embedding (optional)
        embedding = await workflow.execute_activity("generate_embedding", product)
        
        # 3. Upsert to Brain
        result = await workflow.execute_activity("upsert_to_brain", {...})
        
        return {"brain_id": result["id"]}
```

---

## Brain Integration

Commerce integrates with Brain for knowledge storage and semantic search.

### Configuration

```bash
# Environment Variables
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_BRAIN_MODE=grpc  # or 'local' for development
COMMERCE_BRAIN_SYNC_ENABLED=true
```

### Signal-Based Sync

When products are saved, Django signals queue a Temporal workflow:

```python
# catalogue/signals.py
@receiver(post_save, sender=Product)
def sync_product_to_brain(sender, instance, created, **kwargs):
    async def _schedule_workflow():
        client = await _get_temporal_client()
        await client.start_workflow(
            SyncProductToBrainWorkflow.run,
            SyncProductParams(product_id=instance.pk),
            id=f"sync-product-{instance.pk}-{timestamp}",
            task_queue="commerce-tasks",
        )
    
    async_to_sync(_schedule_workflow)()
```

### Local Mode Development

For development without running Brain gRPC server:

```bash
export CONTEXT_BRAIN_MODE=local
./dev.sh
```

### pgvector Semantic Search

Products support local semantic search via pgvector:

```python
# catalogue/models.py
class Product(AbstractProduct):
    embedding = VectorField(dimensions=1536, null=True)
    
    @classmethod
    def semantic_search(cls, query_embedding: list[float], limit: int = 10):
        from pgvector.django import CosineDistance
        return (
            cls.objects.filter(embedding__isnull=False)
            .annotate(distance=CosineDistance("embedding", query_embedding))
            .order_by("distance")[:limit]
        )
```

---

## Editor UI

Web-based product editor using AG-UI components.

### Endpoints

| URL | Description |
|-----|-------------|
| `/ag-ui/products/` | Product list with filters |
| `/ag-ui/products/<id>/` | Product detail editor |
| `/ag-ui/dealers/` | Dealer management |
| `/django-admin/` | Django admin interface |

### Templates

```
src/editor_ui/templates/
├── base.html
├── products/
│   ├── list.html
│   └── detail.html
└── components/
    ├── taxonomy_tree.html
    └── match_panel.html
```

---

## Configuration

### Environment Variables

```bash
# Database
DATABASE_URL="postgres://user:pass@localhost:5432/commerce"

# Services
BRAIN_GRPC_HOST="localhost:50051"
TEMPORAL_HOST="localhost:7233"

# Django
SECRET_KEY="..."
DEBUG=false
ALLOWED_HOSTS=".example.com"

# Channels (optional)
HOROSHOP_API_KEY="..."
PROM_API_KEY="..."
```

### Django Settings

```python
# src/config/settings.py
from environ import Env

env = Env()

DATABASES = {
    "default": env.db("DATABASE_URL")
}

INSTALLED_APPS = [
    # Django
    "django.contrib.admin",
    # Oscar
    "oscar.config.Shop",
    # Local
    "catalogue",
    "harvester",
    "editor_ui",
]
```

---

## Running

### Development

```bash
# Apply migrations
uv run python manage.py migrate

# Run server
uv run python manage.py runserver

# Create superuser
uv run python manage.py createsuperuser
```

### Production (Docker)

```dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY . .
RUN pip install -e ".[all]"
CMD ["gunicorn", "config.wsgi:application", "-b", "0.0.0.0:8000"]
```

---

## CLI Commands

| Command | Description |
|---------|-------------|
| `mise run harvest` | Run harvester for supplier |
| `mise run taxonomy_sync` | Sync taxonomy to Brain |
| `mise run db_shell` | Database REPL |
| `mise run sync_images` | Sync product images |

---

## Testing

```bash
# Run all tests
uv run pytest

# Django-specific
uv run pytest --reuse-db

# Coverage
uv run pytest --cov=harvester
```

---

## Key Files Reference

| File | Purpose |
|------|---------|
| `src/harvester/models.py` | DealerProduct, ImportRaw models |
| `src/harvester/transformers/base.py` | Base transformer class |
| `src/harvester/metadata/` | Taxonomy YAML definitions |
| `src/modules/gardener/activities.py` | Enrichment activities |
| `src/config/settings.py` | Django configuration |

---

## Links

- **Documentation**: https://contextcommerce.dev
- **Repository**: https://github.com/ContextUnity/contextcommerce
- **Harvester Guide**: https://contextcommerce.dev/guides/harvester/

---

*Last updated: February 2026*