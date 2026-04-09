"""Catalogue signals — Brain sync is handled by Huey background tasks.

Oscar Product brain sync is batch-based and explicit:

1. **After bulk import**: `mise run sync-to-brain`
2. **Scheduled**: Periodic Huey task syncs changed products
3. **On-demand**: Admin action dispatches sync_product_to_brain()

Per-save signals for Product are intentionally NOT registered here.
DealerProduct signals are in src/harvester/signals.py.
"""

# No signals registered — sync is explicit via batch commands or Huey tasks
