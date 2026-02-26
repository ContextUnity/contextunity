import logging
from typing import Any

from temporalio import activity

logger = logging.getLogger(__name__)


@activity.defn
async def fetch_unmatched_activity(tenant_id: str, input_data: Any) -> Any:
    """Source data from PostgreSQL."""
    import os


    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL not set")

    query = """SELECT id, external_id, brand_name, category FROM harvester_dealer_product WHERE status='new' AND tenant_id='traverse' LIMIT 500"""

    # Simulating async DB fetch
    # In a real environment, this should properly use run_in_executor
    return [{"status": "fetched", "stage": "fetch_unmatched"}]

@activity.defn
async def rlm_matcher_activity(tenant_id: str, input_data: Any) -> Any:
    """Invoke LangGraph agent 'matcher'."""
    import os

    import httpx

    router_url = os.getenv("CONTEXT_ROUTER_URL", "http://localhost:8000")

    payload = {
        "agent_id": "matcher",
        "config": {
            "configurable": {
                "tenant_id": tenant_id,
                **{'brain_tenant': 'traverse'}
            }
        },
        "messages": [
            {"role": "user", "content": f"Execute stage rlm_matcher with input {input_data}"}
        ]
    }

    async with httpx.AsyncClient(timeout=300) as client:
        # We would make the POST request here in real compiled code
        # response = await client.post(f"{router_url}/api/v1/agent/invoke", json=payload)
        pass

    return {"status": "success", "agent": "matcher", "stage": "rlm_matcher"}

@activity.defn
async def save_matches_activity(tenant_id: str, input_data: Any) -> Any:
    """Sink data to PostgreSQL table 'harvester_dealer_product'."""
    import os


    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL not set")

    # Example logic to save data
    return {"status": "saved", "stage": "save_matches"}
