"""
Harvest Workflow — vendor data import orchestration.

Plain async function, called by Huey task or management command.
"""

from __future__ import annotations

from typing import Any, Dict

from contextcore import get_context_unit_logger

from .activities import fetch_vendor_data, save_to_catalog, transform_raw_data

logger = get_context_unit_logger(__name__)


async def run_harvest(supplier_code: str, tenant_id: str) -> Dict[str, Any]:
    """Execute the harvest pipeline.

    Steps:
    1. Fetch raw data from vendor URL/file
    2. Transform using supplier-specific transformer
    3. Save to catalog

    Args:
        supplier_code: Supplier identifier
        tenant_id: Tenant for multi-tenancy
    """
    # 1. Fetch raw data
    fetch_result = await fetch_vendor_data(supplier_code, tenant_id)

    if fetch_result.get("error"):
        return {"status": "error", "error": fetch_result["error"]}

    # 2. Transform
    transform_result = await transform_raw_data(supplier_code, fetch_result["raw_items"])

    # 3. Save to Catalog
    save_result = await save_to_catalog(transform_result["items"], supplier_code, tenant_id)

    return {
        "status": "success",
        "supplier": supplier_code,
        "fetched": fetch_result.get("count", 0),
        "transformed": transform_result.get("count", 0),
        "saved": save_result.get("count", 0),
    }
