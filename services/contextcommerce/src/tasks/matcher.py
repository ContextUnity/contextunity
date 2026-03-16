"""Matcher background tasks via Huey.

Allows PIM admin to dispatch product matching without blocking the web request.
"""

import asyncio
import logging

from huey.contrib.djhuey import db_task, task

logger = logging.getLogger(__name__)


@db_task()
def run_matcher_task(
    tenant_id: str = "traverse",
    dealer_code: str = "",
    target_brand: str = "",
    custom_prompt: str = "",
):
    """Run product matching pipeline in background (calls gRPC activities)."""
    from src.modules.matcher.workflow import run_product_matching

    logger.info("Matcher task started: tenant=%s dealer=%s brand=%s", tenant_id, dealer_code, target_brand)

    result = asyncio.run(
        run_product_matching(
            tenant_id=tenant_id,
            dealer_code=dealer_code,
            target_brand=target_brand,
            custom_prompt=custom_prompt,
        )
    )

    logger.info("Matcher task completed: %s", result)
    return result


@task()
def run_matcher_dispatch_task(
    tenant_id: str = "traverse",
    dealer_code: str = "",
    target_brand: str = "",
    custom_prompt: str = "",
    force_not_matched: bool = False,
):
    """Dispatch RLM matcher via Router's execute_agent gRPC.

    Creates a service token inside the worker, calls Router, and
    reports errors to the progress store for PIM UI.
    """

    async def _execute_graph():
        from contextcore.sdk import RouterClient
        from contextcore.tokens import mint_service_token

        # Mint a tenant-restricted token for the task execution
        token = mint_service_token(
            token_id="commerce-matcher-huey",
            permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
            allowed_tenants=(tenant_id,),
            ttl_s=3600,
        )

        async with RouterClient(token=token) as client:
            import time

            from src.mcp.tools._matcher_progress import append_event, get_latest_run_id

            run_id = get_latest_run_id()

            # 1. Run Gardener for Dealer Products
            if run_id:
                append_event(
                    run_id,
                    {
                        "ts": time.time(),
                        "event": "stage",
                        "stage": "gardener_dealer",
                        "status": "running",
                        "message": "Нормалізація товарів постачальників...",
                    },
                )
            await client.execute_agent(
                graph_name="gardener",
                payload={"brand": target_brand, "source": "dealer", "only_new": True, "batch_size": 200},
                tenant_id=tenant_id,
            )

            # 2. Run Gardener for Oscar Products
            if run_id:
                append_event(
                    run_id,
                    {
                        "ts": time.time(),
                        "event": "stage",
                        "stage": "gardener_oscar",
                        "status": "running",
                        "message": "Нормалізація товарів каталогу...",
                    },
                )
            await client.execute_agent(
                graph_name="gardener",
                payload={"brand": target_brand, "source": "oscar", "only_new": True, "batch_size": 200},
                tenant_id=tenant_id,
            )

            # 3. Match
            if run_id:
                append_event(
                    run_id,
                    {
                        "ts": time.time(),
                        "event": "stage",
                        "stage": "rlm",
                        "status": "running",
                        "message": "Ініціалізація Matcher...",
                    },
                )

            from django.conf import settings

            resp = await client.execute_agent(
                graph_name="rlm_bulk_matcher",
                payload={
                    "dealer_code": dealer_code,
                    "target_brand": target_brand,
                    "custom_prompt": custom_prompt,
                    "force_not_matched": force_not_matched,
                    "rlm_model": getattr(settings, "CONTEXTROUTER_MATCHER_MODEL", "mercury-2"),
                    "rlm_reasoning": getattr(settings, "CONTEXTROUTER_MATCHER_MODEL_REASONING", "none"),
                },
                tenant_id=tenant_id,
            )
            return resp

    try:
        asyncio.run(_execute_graph())
    except Exception as exc:
        logger.exception("Matcher dispatch failed")
        # Report error to progress store so PIM UI stops spinning
        try:
            import time

            from src.mcp.tools._matcher_progress import append_event, get_latest_run_id

            rid = get_latest_run_id()
            if rid:
                err_msg = str(exc)
                if "Cancelling all calls" in err_msg or "StatusCode.UNAVAILABLE" in err_msg:
                    err_msg = "З'єднання з сервером перервано або скасовано (Router unavailable)."
                else:
                    err_msg = f"Помилка: {err_msg[:200]}"

                append_event(
                    rid,
                    {
                        "ts": time.time(),
                        "event": "stage",
                        "stage": "rlm",
                        "status": "error",
                        "message": err_msg,
                    },
                )
        except Exception:
            pass
