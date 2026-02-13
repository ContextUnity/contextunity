# ContextCommerce Taxonomy Rules

## Architecture

1. **Brain is Source of Truth**: All canonical taxonomy lives in ContextBrain
   - `catalog_taxonomy` - approved terms
   - `gardener_pending` - review queue
   
2. **Commerce is Consumer**: Commerce reads from Brain, doesn't store taxonomy locally
   - DEPRECATED: `TaxonomyTerm`, `TaxonomyMapping` models (migration pending)

## Data Flow

```
Harvester Import
      │
      ▼
TaxonomyService.normalize()
      │
      ├── Cache hit ──────────▶ Use cached path
      │
      ├── Brain lookup ───────▶ Query catalog_taxonomy
      │                              │
      │                              └── Found ──▶ Cache & use
      │
      └── Not found ──────────▶ queue_for_gardener()
                                     │
                                     ▼
                              gardener_pending
```

## Integration Rules

1. **BrainTaxonomyClient**: Use for all taxonomy operations
   ```python
   from src.harvester.services import get_brain_client
   
   client = get_brain_client()
   match = client.search_taxonomy("categories", raw_value)
   ```

2. **Queue Unmatched**: Always queue unmatched items
   ```python
   if not match:
       normalizer.queue_for_gardener(
           item_type="category",
           raw_value=raw_category,
           context={"sku": sku, "name": name}
       )
   ```

3. **Don't Block Import**: Taxonomy miss should not fail import
   - Set `metadata.taxonomy_matched = false`
   - Continue with next item

## Environment Variables

```bash
CONTEXT_BRAIN_URL=localhost:50051
BRAIN_DATABASE_URL=postgres://user:pass@localhost:5432/traverse
BRAIN_CLIENT_MODE=db  # 'db' or 'grpc'
```

## Files

| File | Purpose |
|------|---------|
| `src/harvester/services/brain_client.py` | Brain connection |
| `src/harvester/utils/normalizer.py` | TaxonomyService |
| `src/harvester/management/commands/harvester_run.py` | Import command |

## Testing

```python
# Test taxonomy lookup
from src.harvester.services import get_brain_client
client = get_brain_client()
match = client.search_taxonomy("colors", "dark blue")
print(match)  # TaxonomyMatch(path='navy', ...)

# Test queue
client.create_pending_item("color", "weird-color", {"sku": "123"})
```
