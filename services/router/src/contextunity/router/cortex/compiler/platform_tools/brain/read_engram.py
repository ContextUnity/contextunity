"""Authorized curated Engram platform-tool reader."""

from __future__ import annotations

from contextunity.core.engram_view import EngramViewRequest
from contextunity.core.search_cells import SearchScope

from contextunity.router.cortex.compiler.platform_tools.helpers.base import resolve_tenant_and_token
from contextunity.router.cortex.compiler.platform_tools.helpers.contracts import PlatformResult
from contextunity.router.cortex.types import GraphState

from .client import get_brain_client
from .schemas import BrainGetEngramConfig

_MAX_ELIGIBILITY_REASON_CHARS = 512


def _effective_scope(config: BrainGetEngramConfig) -> SearchScope:
    """Use a static narrowing selector or the verified tenant authority."""
    return config.scope if config.scope is not None else SearchScope(mode="tenant")


async def brain_get_engram_executor(
    state: GraphState, config: BrainGetEngramConfig
) -> PlatformResult:
    """Read one eligible Engram through the verified Brain SDK boundary."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_get_engram")
    client = get_brain_client(tenant_id, access_token)
    record = await client.get_engram(
        engram_id=str(config.engram_id), scope=_effective_scope(config)
    )
    if record is None:
        return {"eligible": False, "reason": "not_authorized_or_not_found"}
    if not record.eligibility.eligible:
        return {
            "eligible": False,
            "reason": record.eligibility.reason[:_MAX_ELIGIBILITY_REASON_CHARS],
        }
    view = await client.get_engram_view(
        EngramViewRequest(
            engram_id=record.engram_id,
            scope=_effective_scope(config),
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )
    )
    if view is not None:
        return {"kind": "view", "view": view.model_dump(mode="json")}

    # A rejected View never authorizes stale canonical content as fallback.
    fresh_record = await client.get_engram(
        engram_id=str(config.engram_id), scope=_effective_scope(config)
    )
    if fresh_record is None:
        return {"eligible": False, "reason": "not_authorized_or_not_found"}
    if not fresh_record.eligibility.eligible:
        return {
            "eligible": False,
            "reason": fresh_record.eligibility.reason[:_MAX_ELIGIBILITY_REASON_CHARS],
        }
    return {"kind": "markdown", "markdown": fresh_record.model_dump(mode="json")}


__all__ = ["brain_get_engram_executor"]
