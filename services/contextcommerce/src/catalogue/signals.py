"""Catalogue signals - removed by design.

This module previously contained per-save Product signals that fired Temporal
workflows for Brain sync. This was an anti-pattern because:

1. **Inefficient**: Bulk imports (9,000+ products) triggered 9,000+ Temporal workflows
2. **Coupled**: Django ORM signals shouldn't know about external services
3. **Wrong abstraction**: Temporal is for durable async batch jobs, not per-record

## Correct Architecture

Brain sync should be batch-based:

1. **After bulk import**: `mise run sync-to-brain`
2. **Scheduled job**: Temporal workflow syncs changed products periodically
3. **On-demand**: Admin action to sync selected products

## Example batch sync command

```python
# scripts/sync_to_brain.py
from src.catalogue.models import Product
from contextcore import BrainClient

client = BrainClient()

# Sync changed products in batches
products = Product.objects.filter(date_updated__gte=last_sync)
for batch in chunked(products, 100):
    client.upsert_products(batch)
```

## Integration points

- Brain sync via: ContextBrain gRPC API
- Orchestration via: Temporal batch workflows (not per-product)
- Trigger: Scheduled or manual after import operations
"""

# No signals registered - sync is explicit via batch commands
