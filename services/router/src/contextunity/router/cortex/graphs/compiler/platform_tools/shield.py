"""Shield Platform Tools — executors for compiled graph nodes.

Registers only the Shield operations that exist in the live gRPC contract.
"""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from pydantic import BaseModel, Field

logger = get_contextunit_logger(__name__)


class ShieldScanConfig(BaseModel, frozen=True):
    """Config for shield_scan tool."""

    model_config = {"extra": "forbid"}

    categories: list[str] = Field(default_factory=list)


# ── Executor Functions ──────────────────────────────────────────────


def _get_shield_client(tenant_id: str = "default"):
    """Get ShieldClient for a tenant."""
    from contextunity.core.sdk import ShieldClient

    from contextunity.router.core.brain_token import get_brain_service_token

    return ShieldClient(tenant_id=tenant_id, token=get_brain_service_token())


async def _shield_scan_executor(state: dict[str, Any], config: ShieldScanConfig) -> dict[str, Any]:
    """Scan content for safety violations."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    content = state.get("final_output", "")
    if isinstance(content, dict):
        content = str(content)

    client = _get_shield_client(tenant_id)
    result = await client.scan(content=str(content), categories=config.categories)
    if "error" in result:
        raise RuntimeError(f"Shield scan failed: {result.get('message') or result['error']}")

    blocked = bool(result.get("blocked", False))
    allowed = bool(result.get("allowed", not blocked))
    return {"scan_result": result, "safe": allowed and not blocked}


# ── Registration ────────────────────────────────────────────────────


def register_shield_tools(registry) -> None:
    """Register live Shield tools into a PlatformToolRegistry."""
    registry.register("shield_scan", _shield_scan_executor, ShieldScanConfig, ["shield:scan"])


__all__ = ["register_shield_tools", "ShieldScanConfig"]
