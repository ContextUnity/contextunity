# Site Integration & Sync Strategy

> Status: ✅ Import done, push pending
> Connector: `projects/traverse/connectors/` (refactored module)

## Architecture

```
Read:  Storefront API → Connector → Oscar Product (import ✅)
Write: Oscar Product → Connector → Storefront API (push TODO)
```

## Variant Strategy

- Group by `title.ua` → Abstract Parent (PARENT-xxx) + Children
- Parent: synthetic UPC, no images, only title/category/class
- Children: real UPC, variant-specific images, price/stock

## Import Status (✅ Done)

- Category sync with external_id (91 categories)
- Brand sync (180 wiki.Brand, 76 with external_id)
- ProductClass via Structural Signature Matching (39 classes)
- Product sync with translations (~9,338 products)
- Abstract Parent variant model
- Structured extra_attrs (warranty, SEO, images)
- ProductImage sync, color extraction, slug sanitization

## Pending

### Incremental Sync
- Use `modified_from` in `/api/catalog/export/`
- Track last sync timestamp
- Replace full 9k export with delta

### Oscar → Horoshop Push (P0)

> **Детальний план:** `plans/commerce/oscar-to-horoshop-push.md`

**Endpoint:** POST `/api/catalog/import/`

**Phased approach:**

| Phase | Scope | Status |
|-------|-------|--------|
| 1 — Price & Stock (MVP) | price, price_old, presence, visibility | ❌ TODO |
| 2 — Content | title, description, SEO, brand — all `{ua, en}` | ❌ TODO |
| 3 — Images | images, gallery_common (+override options) | ❌ TODO |
| 4 — Full Sync | characteristics `{ua, en}`, categories, icons, residues | ❌ TODO |

**Admin Config:** `HoroshopSyncConfig` Django model (singleton):
- Granular toggles per field group (sync_price, sync_title, sync_images, etc.)
- `images_override` / `gallery_common_override` booleans
- `dry_run` mode, `incremental_mode`, batch_size
- `push_children_only = True` (skip PARENT abstracts)

**Price mapping:**
```
Oscar:  StockRecord.price=1500, Product.sale_price=1200
  ↓
Horoshop: price=1200, price_old=1500, discount=20
```

**Rules:** Push CHILD + STANDALONE only, skip PARENT.

### Image Pipeline
1. **Current:** source URLs in `extra_attrs.images[]`
2. **TODO:** Background upload to CDN → fill `cdn_url`
3. **Future:** Switch frontend to `cdn_url`

## Connector Interface

```python
class BaseConnector:
    async def sync_categories(self) -> SyncResult
    async def sync_brands(self) -> SyncResult
    def sync_products(self) -> SyncResult
    async def sync_all(self) -> dict[str, SyncResult]
```

Connectors live in `projects/{project}/connectors/`.
