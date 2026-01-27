---
description: How to import products and trigger taxonomy classification
---

# Taxonomy Import Flow

## Overview

This workflow imports supplier products and queues unmatched taxonomy items for AI classification.

## Steps

// turbo
1. Check Brain DB connection:
   ```bash
   cd /home/oleksii/Projects/cu/contextcommerce
   python manage.py shell -c "from src.harvester.services import get_brain_client; print(get_brain_client())"
   ```

2. Run harvester with transform (triggers taxonomy matching):
   ```bash
   python manage.py harvester_run <supplier_code> --transform
   ```

3. Check what was queued for Gardener:
   ```bash
   psql $BRAIN_DATABASE_URL -c "SELECT item_type, raw_value, count(*) FROM gardener_pending WHERE status='pending' GROUP BY item_type, raw_value ORDER BY count DESC LIMIT 20"
   ```

4. Run Gardener to classify (in another terminal):
   ```bash
   cd /home/oleksii/Projects/cu/contextworker
   python -m contextworker --agent gardener
   ```

5. Review proposals in Admin UI or:
   ```bash
   psql $BRAIN_DATABASE_URL -c "SELECT item_type, raw_value, proposal FROM gardener_pending WHERE status='proposed' LIMIT 10"
   ```

6. Approve proposals (Admin UI or manual SQL):
   ```sql
   -- Approve a proposal
   INSERT INTO catalog_taxonomy (tenant_id, domain, path, name, keywords)
   SELECT 'default', item_type, proposal, proposal, ARRAY[raw_value]
   FROM gardener_pending WHERE id = 123;
   
   UPDATE gardener_pending SET status = 'approved' WHERE id = 123;
   ```

7. Re-run harvester to apply approved taxonomy:
   ```bash
   python manage.py harvester_run <supplier_code> --transform
   ```

## Expected Results

- Products with matched taxonomy: `metadata.taxonomy_matched = true`
- Unmatched items: Added to `gardener_pending`
- After Gardener: Proposals available for review
- After approval: Next import will match correctly
