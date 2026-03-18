"""Commerce — Shared Router dispatch utilities.

Extracts duplicated patterns from enrich.py, dispatch.py, gardener*.py:
- Token resolution (HTTP request → mint_service_token fallback)
- Async graph dispatch in background thread
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any

from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)

# Standard permissions for Commerce → Router graph dispatch
_COMMERCE_PERMISSIONS = ("agent:execute", "router:invoke", "dispatcher:execute")
_TOKEN_TTL_S = 3600


def get_or_mint_token(request=None, *, token_id: str = "commerce-service") -> tuple[Any, str]:
    """Resolve token from HTTP request or mint a service token.

    Returns (token, tenant_id) tuple.

    Usage:
        token, tenant_id = get_or_mint_token(request, token_id="commerce-enricher")
        # or without request (CLI commands):
        token, tenant_id = get_or_mint_token(token_id="commerce-gardener-cli")
    """
    from contextcore import load_shared_config_from_env
    from contextcore.sdk.identity import get_tenant_id
    from contextcore.token_utils import extract_and_verify_token_from_http_request
    from contextcore.tokens import mint_service_token

    token = None
    if request is not None:
        config = load_shared_config_from_env()
        token = extract_and_verify_token_from_http_request(
            request,
            shield_url=config.shield_url,
            service_name="commerce",
        )

    if token:
        tenant_id = token.allowed_tenants[0] if token.allowed_tenants else (get_tenant_id() or "traverse")
        return token, tenant_id

    tenant_id = get_tenant_id() or "traverse"
    token = mint_service_token(
        token_id=token_id,
        permissions=_COMMERCE_PERMISSIONS,
        allowed_tenants=(tenant_id,),
        ttl_s=_TOKEN_TTL_S,
    )
    return token, tenant_id


def dispatch_graph_async(
    *,
    token: Any,
    graph_name: str,
    payload: dict[str, Any],
    tenant_id: str,
    on_error: Any | None = None,
) -> threading.Thread:
    """Run a Router graph in a background daemon thread.

    Returns the started thread (for testing or join).

    Usage:
        token, tenant_id = get_or_mint_token(request)
        dispatch_graph_async(
            token=token,
            graph_name="gardener",
            payload={"brand": "Osprey", ...},
            tenant_id=tenant_id,
        )
    """

    def _run():
        async def _execute():
            from contextcore.sdk import RouterClient

            async with RouterClient(token=token) as client:
                return await client.execute_agent(
                    graph_name=graph_name,
                    payload=payload,
                    tenant_id=tenant_id,
                )

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_execute())
        except Exception as exc:
            logger.error("Background graph dispatch failed (%s): %s", graph_name, exc)
            if on_error:
                on_error(exc)
        finally:
            loop.close()

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    return thread
