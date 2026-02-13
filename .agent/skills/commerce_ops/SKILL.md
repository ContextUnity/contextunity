---
name: Commerce Operations
description: Manage ContextCommerce products, suppliers, and catalog.
---

# Commerce Operations Skill

Use this skill to manage the PIM (Product Information Management) system.

## Tools
- `django-admin`: Use `python manage.py` commands in `contextcommerce`.

## Common Tasks

### 1. Run Harvester Manually
```bash
cd contextcommerce
python manage.py harvester_run <supplier_code>
```

### 2. Check Supplier Status
```sql
SELECT * FROM harvester_dealer;
```

### 3. Review Enrichment
```sql
SELECT id, sku, enrichment FROM harvester_dealerproduct WHERE status = 'enriched' LIMIT 5;
```
